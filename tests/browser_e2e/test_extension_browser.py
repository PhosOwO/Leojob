from __future__ import annotations

import html
import json
import os
import re
import shutil
import sqlite3
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
playwright_api = pytest.importorskip("playwright.sync_api", reason="install the optional Playwright browser-test dependency")
BrowserContext = playwright_api.BrowserContext
Playwright = playwright_api.Playwright
sync_playwright = playwright_api.sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from jat.capture.session_helper import _build_handler


ROOT = Path(__file__).resolve().parents[2]
EXTENSION_SOURCE = ROOT / "extensions" / "job-application-tracker-capture"
def _free_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


def _wait_for_http(url: str, process: subprocess.Popen[bytes], timeout: float = 20) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("Dashboard exited before its local test server became ready")
        try:
            with urllib.request.urlopen(url, timeout=1) as response:
                if response.status == 200:
                    return
        except (OSError, urllib.error.URLError):
            time.sleep(0.1)
    raise TimeoutError("Dashboard did not become ready for the browser test")


def _profile_fixture() -> dict[str, object]:
    source = os.environ.get("JAT_BROWSER_TEST_PROFILE")
    if source:
        payload = json.loads(Path(source).expanduser().read_text(encoding="utf-8"))
        if isinstance(payload, dict) and isinstance(payload.get("profile"), dict):
            payload = payload["profile"]
        if not isinstance(payload, dict) or not isinstance(payload.get("basic"), dict):
            raise ValueError("JAT_BROWSER_TEST_PROFILE must contain a profile object with a basic section")
        return payload
    database_source = os.environ.get("JAT_BROWSER_TEST_DATABASE")
    if database_source:
        database_path = Path(database_source).expanduser().resolve()
        if not database_path.is_file():
            raise ValueError("JAT_BROWSER_TEST_DATABASE does not point to an existing local database")
        with sqlite3.connect(database_path.as_uri() + "?mode=ro", uri=True) as connection:
            active = connection.execute(
                "SELECT value FROM app_metadata WHERE key='active_resume_fill_profile_id'"
            ).fetchone()
            if not active:
                raise ValueError("The selected local database has no confirmed active resume profile")
            row = connection.execute(
                "SELECT profile_json FROM resume_fill_profiles WHERE profile_id=?", (str(active[0]),)
            ).fetchone()
        profile = json.loads(str(row[0])) if row else None
        if not isinstance(profile, dict) or not isinstance(profile.get("basic"), dict):
            raise ValueError("The selected local database has no valid confirmed resume profile")
        return profile
    return {
        "basic": {"name": "浏览器测试用户", "email": "browser-test@example.invalid"},
        "job_intent": {"target_role": "自动化测试工程师"},
        "education": [], "experience": [], "internships": [], "projects": [],
        "application_extra": {"custom_fields": {}},
    }


def _fill_target(profile: dict[str, object]) -> tuple[str, str]:
    basic = profile.get("basic") if isinstance(profile.get("basic"), dict) else {}
    intent = profile.get("job_intent") if isinstance(profile.get("job_intent"), dict) else {}
    for label, value in (("姓名", basic.get("name")), ("邮箱", basic.get("email")), ("手机号码", basic.get("phone")), ("目标职位", intent.get("target_role"))):
        if isinstance(value, str) and value.strip():
            return label, value.strip()
    raise ValueError("Browser test profile needs at least one non-empty name, email, phone, or target_role")


def _start_form_server() -> ThreadingHTTPServer:
    class FormHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path == "/identity-in-work-context":
                page = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><main>
                <section><h2>工作经历</h2>
                <label for="misnested-id-number">证件号码</label><input id="misnested-id-number">
                <label for="misnested-age">年龄</label><input id="misnested-age">
                </section></main></html>"""
                body = page.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path == "/aria-dates":
                page = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><main>
                <section><h2>教育背景</h2><div class="date-range" data-record-index="0">
                <select id="aria-start-year" aria-label="开始年份"><option value=""></option><option value="2018">2018年</option></select>
                <select id="aria-start-month" aria-label="开始月份"><option value=""></option><option value="9">9月</option></select>
                <select id="aria-end-year" aria-label="结束年份"><option value=""></option><option value="2022">2022年</option></select>
                <select id="aria-end-month" aria-label="结束月份"><option value=""></option><option value="6">6月</option></select>
                </div></section></main></html>"""
                body = page.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path == "/split-dates":
                page = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><main>
                <section><h2>实习经历</h2><div data-record-index="0">
                <div class="start-components"><input aria-label="年份"><input aria-label="月份"></div>
                <div class="end-components"><input aria-label="年份"><input aria-label="月份"></div>
                </div></section></main></html>"""
                body = page.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path == "/custom-no-option":
                page = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><main>
                <section><h2>个人信息</h2><div class="Select-container">
                <label for="no-option-gender">性别</label><input id="no-option-gender">
                </div></section></main></html>"""
                body = page.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path == "/nested-label-control":
                page = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><main>
                <section><h2>个人信息</h2><div class="field-group">
                <label>姓名</label><input id="placeholder-name" value="请输入姓名">
                <input id="rejected-email" aria-label="邮箱">
                </div></section><script>
                document.getElementById('rejected-email').addEventListener('input', event => {
                  setTimeout(() => { event.target.value = ''; }, 25);
                });
                </script></main></html>"""
                body = page.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path == "/collect-context":
                page = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><main>
                <section><h2>工作经历</h2>
                <label for="collect-id-number">证件号码</label><input id="collect-id-number">
                <label for="collect-unknown-company">雇主简称</label><input id="collect-unknown-company" value="尚未记录的雇主简称">
                </section></main></html>"""
                body = page.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path == "/shadow-records":
                page = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><main><jat-work-form></jat-work-form>
                <script>
                customElements.define('jat-work-form', class extends HTMLElement {
                  connectedCallback() {
                    const root = this.attachShadow({mode: 'open'});
                    root.innerHTML = `<section><h2>工作经历</h2><div class="records">
                      <article data-record-index="0"><label for="shadow-company-1">公司名称</label><input id="shadow-company-1">
                      <label for="shadow-role-1">职位名称</label><input id="shadow-role-1"></article>
                    </div><button type="button">添加工作经历</button></section>`;
                    root.querySelector('button').addEventListener('click', () => setTimeout(() => {
                      root.querySelector('.records').insertAdjacentHTML('beforeend', `<article data-record-index="1">
                        <label for="shadow-company-2">公司名称</label><input id="shadow-company-2">
                        <label for="shadow-role-2">职位名称</label><input id="shadow-role-2"></article>`);
                    }, 30));
                  }
                });
                </script></main></html>"""
                body = page.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path == "/records-no-heading":
                page = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><main>
                <section><label for="orphan-school">学校名称</label><input id="orphan-school"></section>
                </main></html>"""
                body = page.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path == "/records-no-add":
                page = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><main>
                <section><h2>工作经历</h2><label for="work-company-only">公司名称</label><input id="work-company-only"></section>
                </main></html>"""
                body = page.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path == "/ambiguous-add":
                page = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><main>
                <span>教育背景</span><div><article class="label-card"><input aria-label="学校"><input aria-label="专业"><input aria-label="学位"></article>
                <button type="button" onclick="this.insertAdjacentHTML('beforebegin','<article id=ambiguous-row-2><input></article>')">＋ 添加</button>
                <button type="button" onclick="this.insertAdjacentHTML('beforebegin','<article id=ambiguous-row-2><input></article>')">＋ 添加</button></div></main></html>"""
                body = page.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path == "/large-form":
                controls = "".join(f'<label for="large-{index}">通用问题 {index:04d}</label><input id="large-{index}">' for index in range(350))
                page = f'<!doctype html><html lang="zh-CN"><meta charset="utf-8"><main><section><span>个人信息</span>{controls}</section></main></html>'
                body = page.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path == "/records":
                page = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>重复记录测试表单</title><main>
                <ul id="module-navigation" style="position:fixed;right:0;top:0"><li><span>工作经历</span></li><li><span>教育背景</span></li><li><span>实习经历</span></li><li><span>项目经验</span></li></ul>
                <section><strong>个人信息</strong><label for="gender">性别</label><input id="gender" class="choice-select"><label for="highest-education">最高学历</label><input id="highest-education" class="choice-select"></section>
                <section><strong>求职意向</strong><label for="work-years">工作经验</label><input id="work-years"><label for="current-salary">当前薪资</label><input id="current-salary"><label for="expected-city">期望城市</label><input id="expected-city"></section>
                <div class="apply-block-a1f9"><div class="blockTitle-7c21"><span>工作经历</span></div><div class="records-wrap-b81a">
                <div class="label-row-4e22"><label for="work-company-1">公司名称</label><input id="work-company-1"><label for="work-title-1">职位名称</label><input id="work-title-1"><label for="work-duty-1">工作内容</label><textarea id="work-duty-1"></textarea>
                <div class="date-field date-field-3b70"><span>任职时间</span><input id="work-start-year-1" placeholder="年"><input id="work-start-month-1" placeholder="月"><input id="work-end-year-1" placeholder="年"><input id="work-end-month-1" placeholder="月"></div></div>
                </div><button id="add-work" type="button">＋ 添加</button><button type="button">删除</button></div>
                <div class="apply-block-KRDTLLb5hU" data-nav-id="block-educationInfo"><div class="blockTitle-dcmrfhpkg1"><div class="sd-Spacing-education"><span class="text-JHHb1llnzL theme-border-color">教育背景</span><button id="add-education" type="button"><span>添加</span></button></div></div>
                <div class="apply-fields-BzcXI4i2Pm multi-NTCDdF2lci">
                <label for="school-1">学校名称</label><input id="school-1" class="choice-select"><label for="major-1">专业名称</label><input id="major-1" class="choice-select">
                <label for="education-level-1">学历</label><input id="education-level-1" class="choice-select">
                <div class="date-field"><span class="date-title">起止时间</span><input id="edu-start-year-1" placeholder="年" value="2018"><input id="edu-start-month-1" placeholder="月" value="1"><input id="edu-end-year-1" placeholder="年"><input id="edu-end-month-1" placeholder="月"></div>
                </div></div>
                <div class="apply-block-KRDTLLb5hU" data-nav-id="block-practiceInfo"><div class="blockTitle-dcmrfhpkg1"><div class="sd-Spacing-internship"><span class="text-JHHb1llnzL theme-border-color">实习经历</span><button id="add-internship" type="button"><span>添加</span></button></div></div>
                <div class="apply-fields-BzcXI4i2Pm multi-NTCDdF2lci">
                <label for="company-1">公司名称</label><input id="company-1"><label for="intern-title-1">职位名称</label><input id="intern-title-1"><label for="intern-work-1">工作职责</label><textarea id="intern-work-1" placeholder="内容"></textarea>
                <div class="date-field date-field-0a45"><span class="date-title">实习时间</span><input id="intern-start-year-1" placeholder="年"><input id="intern-start-month-1" placeholder="月"><input id="intern-end-year-1" placeholder="年"><input id="intern-end-month-1" placeholder="月"></div>
                </div></div>
                <section><span>语言能力</span><div class="records">
                <div class="entry-row"><label for="language-1">外语语种</label><input id="language-1"><label for="language-proficiency-1">掌握程度</label><input id="language-proficiency-1"><label for="language-listening-1">听说能力</label><input id="language-listening-1"><label for="language-reading-1">读写能力</label><input id="language-reading-1"></div>
                </div><button id="add-language" type="button">＋ 添加</button></section>
                <section><span>项目经验</span><div class="record-item">
                <label for="project-description">项目描述</label><textarea id="project-description"></textarea>
                <label for="project-generic-content">内容</label><textarea id="project-generic-content"></textarea>
                <label for="project-generic-duty">项目职责</label><textarea id="project-generic-duty"></textarea>
                <label for="project-time-range">起止时间</label><input id="project-time-range">
                <div class="date-field"><span class="date-title">起止时间</span><input id="project-start-year" placeholder="年"><input id="project-start-month" placeholder="月"><input id="project-end-year" placeholder="年"><input id="project-end-month" placeholder="月"></div>
                </div></section>
                <section><span>获奖经历</span><div class="records">
                <article class="label-card"><label for="award-name-1">奖项名称</label><input id="award-name-1"><label for="award-level-1">奖励等级</label><input id="award-level-1"><label for="award-date-1">获奖时间</label><input id="award-date-1"></article>
                </div><button id="add-award" type="button">＋ 添加</button></section>
                <section><span>自我评价</span><label for="self-evaluation">自我描述</label><textarea id="self-evaluation"></textarea></section>
                <script>
                document.getElementById('add-education').addEventListener('click', () => setTimeout(() => {
                  document.querySelector('[data-nav-id="block-educationInfo"] .apply-fields-BzcXI4i2Pm').insertAdjacentHTML('beforeend',
                    '<label for="school-2">学校名称</label><input id="school-2" class="choice-select"><label for="major-2">专业名称</label><input id="major-2" class="choice-select">'
                    + '<label for="education-level-2">学历</label><input id="education-level-2" class="choice-select">'
                    + '<div class="date-field"><span class="date-title">起止时间</span><input id="edu-start-year-2" placeholder="年"><input id="edu-start-month-2" placeholder="月"><input id="edu-end-year-2" placeholder="年"><input id="edu-end-month-2" placeholder="月"></div>');
                }, 700));
                document.getElementById('add-work').addEventListener('click', () => setTimeout(() => {
                  document.getElementById('add-work').closest('.apply-block-a1f9').querySelector('.records-wrap-b81a').insertAdjacentHTML('beforeend',
                    '<div class="label-row-4e22"><label for="work-company-2">公司名称</label><input id="work-company-2"><label for="work-title-2">职位名称</label><input id="work-title-2"><label for="work-duty-2">工作内容</label><textarea id="work-duty-2"></textarea>'
                    + '<div class="date-field date-field-3b70"><span>任职时间</span><input id="work-start-year-2" placeholder="年"><input id="work-start-month-2" placeholder="月" value="1"><input id="work-end-year-2" placeholder="年"><input id="work-end-month-2" placeholder="月"></div></div>');
                }, 700));
                document.getElementById('add-internship').addEventListener('click', () => setTimeout(() => {
                  document.querySelector('[data-nav-id="block-practiceInfo"] .apply-fields-BzcXI4i2Pm').insertAdjacentHTML('beforeend',
                    '<label for="company-2">公司名称</label><input id="company-2"><label for="intern-title-2">职位名称</label><input id="intern-title-2"><label for="intern-work-2">工作职责</label><textarea id="intern-work-2" placeholder="内容"></textarea>'
                    + '<div class="date-field date-field-0a45"><span class="date-title">实习时间</span><input id="intern-start-year-2" placeholder="年"><input id="intern-start-month-2" placeholder="月"><input id="intern-end-year-2" placeholder="年"><input id="intern-end-month-2" placeholder="月"></div>');
                }, 700));
                document.getElementById('add-award').addEventListener('click', () => setTimeout(() => {
                  document.getElementById('add-award').closest('section').querySelector('.records').insertAdjacentHTML('beforeend',
                    '<article class="label-card"><label for="award-name-2">奖项名称</label><input id="award-name-2"><label for="award-level-2">奖励等级</label><input id="award-level-2"><label for="award-date-2">获奖时间</label><input id="award-date-2"></article>');
                }, 700));
                document.getElementById('add-language').addEventListener('click', () => setTimeout(() => {
                  document.getElementById('add-language').closest('section').querySelector('.records').insertAdjacentHTML('beforeend',
                    '<div class="entry-row"><label for="language-2">外语语种</label><input id="language-2"><label for="language-proficiency-2">掌握程度</label><input id="language-proficiency-2"><label for="language-listening-2">听说能力</label><input id="language-listening-2"><label for="language-reading-2">读写能力</label><input id="language-reading-2"></div>');
                }, 700));
                const dateOptions = {
                  'edu-start-year-1': ['2018', '2019'], 'edu-start-month-1': ['9', '10'], 'edu-end-year-1': ['2022', '2021'], 'edu-end-month-1': ['6', '7'],
                  'edu-start-year-2': ['2022', '2023'], 'edu-start-month-2': ['9', '10'], 'edu-end-year-2': ['2025', '2024'], 'edu-end-month-2': ['6', '7'],
                  'work-start-year-1': ['2017', '2018'], 'work-start-month-1': ['1', '3'], 'work-end-year-1': ['2019', '2020'], 'work-end-month-1': ['8', '9'],
                  'work-start-year-2': ['2020', '2021'], 'work-start-month-2': ['1', '3'], 'work-end-year-2': ['2023', '2024'], 'work-end-month-2': ['11', '12'],
                  'intern-start-year-1': ['2016', '2015'], 'intern-start-month-1': ['5', '6'], 'intern-end-year-1': ['2018', '2019'], 'intern-end-month-1': ['7', '8'],
                  'intern-start-year-2': ['2021', '2020'], 'intern-start-month-2': ['4', '5'], 'intern-end-year-2': ['2022', '2023'], 'intern-end-month-2': ['10', '11'],
                  'project-start-year': ['2022', '2021'], 'project-start-month': ['1', '2'], 'project-end-year': ['2022', '2023'], 'project-end-month': ['12', '11']
                };
                const choiceOptions = {
                  gender: ['男生', '女生'],
                  'highest-education': ['硕士研究生', '本科'],
                  'school-1': ['测试大学甲', '其他院校'], 'major-1': ['计算机甲', '其他专业'], 'education-level-1': ['本科', '硕士'],
                  'school-2': ['测试大学乙', '其他院校'], 'major-2': ['计算机乙', '其他专业'], 'education-level-2': ['硕士', '本科']
                };
                function setupChoicePickers(root) {
                  for (const input of root.querySelectorAll('.choice-select')) {
                    if (input.dataset.choicePickerReady) continue;
                    input.dataset.choicePickerReady = 'true';
                    input.readOnly = true;
                    input.setAttribute('placeholder', '请选择');
                    const wrapper = document.createElement('label');
                    wrapper.className = 'Select-container';
                    input.parentNode.insertBefore(wrapper, input);
                    wrapper.append(input);
                    input.addEventListener('click', () => {
                      const popup = document.createElement('div');
                      popup.className = 'popup-opaque';
                      const rect = input.getBoundingClientRect();
                      popup.style.cssText = `position:fixed;top:${rect.bottom}px;left:${rect.left}px;background:white;padding:4px;z-index:10000`;
                      const nestedPortal = ['gender', 'highest-education'].includes(input.id);
                      const optionRoot = nestedPortal ? document.createElement('ul') : popup;
                      for (const value of (choiceOptions[input.id] || [])) {
                        const option = document.createElement(nestedPortal ? 'li' : 'div');
                        option.className = 'node-b7';
                        if (nestedPortal) {
                          const text = document.createElement('span');
                          text.textContent = value;
                          option.append(text);
                        } else option.textContent = value;
                        option.addEventListener('click', () => {
                          input.value = value;
                          input.dispatchEvent(new Event('input', { bubbles: true }));
                          input.dispatchEvent(new Event('change', { bubbles: true }));
                          popup.remove();
                        });
                        optionRoot.append(option);
                      }
                      if (nestedPortal) popup.append(optionRoot);
                      if (['gender', 'highest-education'].includes(input.id)) document.body.append(popup);
                      else wrapper.append(popup);
                    });
                  }
                }
                setupChoicePickers(document);
                function setupDatePickers(root) {
                for (const input of root.querySelectorAll('.date-field input')) {
                  if (input.dataset.datePickerReady) continue;
                  input.dataset.datePickerReady = 'true';
                  input.readOnly = true;
                  const wrapper = document.createElement('label');
                  wrapper.className = 'Select-container';
                  input.parentNode.insertBefore(wrapper, input);
                  wrapper.append(input);
                  input.addEventListener('click', () => {
                    const popup = document.createElement('div');
                    popup.className = 'popup-opaque';
                    const rect = input.getBoundingClientRect();
                    popup.style.cssText = `position:fixed;top:${rect.bottom}px;left:${rect.left}px;background:white;padding:4px;z-index:10000`;
                    const showOptions = () => {
                      for (const value of (dateOptions[input.id] || [])) {
                        const option = document.createElement('div');
                        option.className = 'node-a1';
                        option.textContent = value;
                        option.addEventListener('click', () => {
                          input.value = value;
                          input.dispatchEvent(new Event('input', { bubbles: true }));
                          input.dispatchEvent(new Event('change', { bubbles: true }));
                          popup.remove();
                        });
                        popup.append(option);
                      }
                      wrapper.append(popup);
                    };
                    if (input.id === 'work-start-month-1') setTimeout(showOptions, 250);
                    else showOptions();
                  });
                }
                }
                setupDatePickers(document);
                new MutationObserver(records => records.forEach(record => record.addedNodes.forEach(node => {
                  if (node instanceof Element) { setupDatePickers(node); setupChoicePickers(node); }
                }))).observe(document.body, { childList: true, subtree: true });
                </script></main></html>"""
                body = page.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            page = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>本地测试招聘表单</title>
            <main><h1>候选人信息</h1><form>
            <label for="profile-field">__LABEL__</label><input id="profile-field" name="profile-field" autocomplete="off">
            <label for="replace-field">__LABEL__</label><input id="replace-field" name="replace-field" autocomplete="off">
            <section><h2>补充问题</h2><label for="custom-field">网申特别说明</label>
            <textarea id="custom-field">偏好远程面试</textarea></section></form></main></html>""".replace(
                "__LABEL__", html.escape(self.server.profile_label)
            )
            body = page.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, _format: str, *_args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), FormHandler)
    return server


def _start_helper(database: Path, workdir: Path) -> tuple[ThreadingHTTPServer, threading.Thread]:
    sessions_path = workdir / "sessions.toml"
    handler = _build_handler(
        sessions_path=sessions_path,
        token="browser-e2e-local-token",
        database_path=database,
        llm_config_path=workdir / "llm.toml",
    )
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def _dashboard_profile(base_url: str, profile: dict[str, object]) -> dict[str, object]:
    payload = json.dumps({"source_id": "browser-e2e-profile", "profile": profile}).encode("utf-8")
    request = urllib.request.Request(
        f"{base_url}/api/resume/profile/confirm",
        data=payload,
        headers={"Content-Type": "application/json", "Origin": base_url},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=5) as response:
        return json.loads(response.read().decode("utf-8"))


@pytest.mark.browser
def test_dashboard_extension_form_fill_and_collect_roundtrip(tmp_path: Path) -> None:
    """Exercise Dashboard confirmation, extension fill, and local collection save in Chrome."""
    profile = _profile_fixture()
    profile["basic"]["gender"] = "男"
    profile["basic"]["id_number"] = "110105199001011234"
    profile["basic"]["age"] = 36
    profile["education"] = [
        {"school": "测试大学甲", "major": "计算机甲", "education_level": "本科", "degree": "学士", "start_date": "2018-09", "end_date": "2022-06"},
        {"school": "测试大学乙", "major": "计算机乙", "education_level": "硕士", "degree": "硕士", "start_date": "2022-09", "end_date": "2025-06"},
    ]
    profile["experience"] = [
        {"company": "工作公司甲", "role": "工作职位甲", "achievements": "工作经历描述甲", "start_date": "2017", "end_date": "2019-08"},
        {"company": "工作公司乙", "role": "工作职位乙", "achievements": "工作经历描述乙", "start_date": "2020-03", "end_date": "2023-11"},
    ]
    profile["internships"] = [
        {"company": "实习公司甲", "role": "实习职位甲", "achievements": "实习经历描述甲", "start_date": "2016-05", "end_date": "2018-07"},
        {"company": "实习公司乙", "role": "实习职位乙", "achievements": "实习经历描述乙", "start_date": "2021-04", "end_date": "2022-10"},
    ]
    profile["projects"] = [{"name": "测试项目", "summary": "项目摘要专用内容", "responsibility": "项目职责专用内容", "start_date": "2022-01", "end_date": "2022-12", "time_range": "2022-01 至 2022-12"}]
    profile["language_skills"] = [
        {"language": "英语", "proficiency": "熟练", "level": "CET-6", "listening_speaking": "良好", "reading_writing": "优秀"},
        {"language": "日语", "proficiency": "初级", "level": "N3", "listening_speaking": "一般", "reading_writing": "良好"},
    ]
    profile["self_evaluation"] = "认真负责，善于协作"
    profile["awards"] = [
        {"name": "测试奖项甲", "level": "一等奖", "date": "2024-05", "description": "测试获奖描述甲"},
        {"name": "测试奖项乙", "level": "二等奖", "date": "2025-06", "description": "测试获奖描述乙"},
    ]
    label, expected_value = _fill_target(profile)

    database = tmp_path / "browser-e2e.sqlite3"
    workdir = tmp_path / "app-data"
    workdir.mkdir()
    dashboard_port = _free_port()
    dashboard_url = f"http://127.0.0.1:{dashboard_port}"
    dashboard = subprocess.Popen(
        [
            sys.executable, "-m", "jat.cli", "dashboard", "--host", "127.0.0.1",
            "--port", str(dashboard_port), "--database", str(database),
            "--sessions", str(workdir / "sessions.toml"), "--captures-dir", str(workdir / "captures"),
            "--jd-categories", str(workdir / "jd_categories.json"), "--llm-config", str(workdir / "llm.toml"),
        ],
        cwd=workdir,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env={
            **os.environ,
            "PYTHONPATH": os.pathsep.join(filter(None, (str(ROOT / "src"), os.environ.get("PYTHONPATH", "")))),
        },
    )
    helper: ThreadingHTTPServer | None = None
    form_server: ThreadingHTTPServer | None = None
    try:
        _wait_for_http(dashboard_url, dashboard)
        confirmed = _dashboard_profile(dashboard_url, profile)
        assert confirmed.get("ok") is True, "Dashboard did not confirm the test profile"

        helper, _helper_thread = _start_helper(database, workdir)
        extension_copy = tmp_path / "extension"
        shutil.copytree(EXTENSION_SOURCE, extension_copy)
        worker_source = extension_copy / "service_worker.js"
        source = worker_source.read_text(encoding="utf-8")
        source, replacements = re.subn(
            r'const DEFAULT_HELPER_URL = "http://127\.0\.0\.1:8765";',
            f'const DEFAULT_HELPER_URL = "http://127.0.0.1:{helper.server_port}";',
            source,
            count=1,
        )
        if replacements != 1:
            raise RuntimeError("Could not point the temporary extension copy at its isolated helper")
        worker_source.write_text(source, encoding="utf-8")

        form_server = _start_form_server()
        form_server.profile_label = label
        form_thread = threading.Thread(target=form_server.serve_forever, daemon=True)
        form_thread.start()
        form_url = f"http://127.0.0.1:{form_server.server_port}/apply"

        with sync_playwright() as playwright:
            context = _launch_chrome(playwright, tmp_path / "chrome-profile", extension_copy)
            worker = _extension_worker(context)
            page = context.new_page()
            page.goto(form_url, wait_until="domcontentloaded")
            tab_id = worker.evaluate(
                "async (url) => (await chrome.tabs.query({})).find(tab => tab.url === url)?.id",
                form_url,
            )
            assert isinstance(tab_id, int), "Chrome did not expose the local form tab to the extension"

            fill_result = worker.evaluate("tabId => autofillCurrentPage(tabId, false)", tab_id)
            assert fill_result.get("filled", 0) >= 1, "Extension did not fill the profile field"
            assert page.locator("#profile-field").input_value() == expected_value, "Extension did not fill the profile field"

            replacement = page.locator("#replace-field")
            replacement.fill("表单中的原有值")
            focus_tracked = worker.evaluate(
                "async tabId => { for (let i=0; i<40 && !manualTargetFrameByTab.has(tabId); i++) await new Promise(r => setTimeout(r, 50)); return manualTargetFrameByTab.has(tabId); }",
                tab_id,
            )
            assert focus_tracked is True, "Extension did not track the selected page field"
            kept = worker.evaluate(
                "args => fillProfileValues(args.tabId, [{label: args.label, value: args.value}], false)",
                {"tabId": tab_id, "label": label, "value": expected_value},
            )
            assert kept.get("skipped") == 1, "Manual fill should preserve existing field content"
            replaced = worker.evaluate(
                "args => fillProfileValues(args.tabId, [{label: args.label, value: args.value}], true)",
                {"tabId": tab_id, "label": label, "value": expected_value},
            )
            assert replaced.get("filled") == 1, "Explicit replacement did not fill the selected field"
            assert replacement.input_value() == expected_value, "Explicit replacement did not update the selected field"

            panel = context.new_page()
            extension_id = worker.evaluate("chrome.runtime.id")
            panel.add_init_script(
                f"""(() => {{
                  const tabId = {tab_id};
                  const tabUrl = {json.dumps(form_url)};
                  const originalQuery = chrome.tabs.query.bind(chrome.tabs);
                  chrome.tabs.query = (queryInfo = {{}}, callback) => {{
                    if (queryInfo.active && queryInfo.currentWindow) {{
                      const result = Promise.resolve([{{id: tabId, url: tabUrl, active: true, currentWindow: true}}]);
                      if (typeof callback === "function") {{ result.then(callback); return; }}
                      return result;
                    }}
                    return originalQuery(queryInfo, callback);
                  }};
                }})();""",
            )
            panel.goto(f"chrome-extension://{extension_id}/ui/side_panel.html", wait_until="domcontentloaded")
            panel.wait_for_function(
                "() => document.getElementById('connection')?.textContent?.includes('Dashboard 已连接')",
                timeout=15_000,
            )
            panel.locator(".field-group").first.click()
            connection_status = panel.locator("#connection").inner_text()
            rendered_profile = panel.locator("#field-groups").inner_text()
            assert "Dashboard 已连接" in connection_status, "Extension panel did not connect to the local profile helper"
            assert label in rendered_profile, "Extension panel did not render the confirmed profile"

            panel.locator("#collect-page").click()
            preview = panel.locator("#collect-preview")
            preview.wait_for(state="visible", timeout=10_000)
            candidates = panel.locator("#collect-fields .collect-field")
            assert candidates.count() == 1, "Collection preview should show the single unknown field"
            value_editor = candidates.locator("textarea")
            assert value_editor.input_value() == "偏好远程面试", "Collection preview did not show the page value"
            value_editor.fill("测试确认后保存")
            save_button = panel.locator("#save-collect")
            value_editor.fill("")
            assert save_button.is_disabled(), "Save should be disabled when a selected value is empty"
            value_editor.fill("测试确认后保存")
            assert not save_button.is_disabled(), "Save should be enabled for a selected non-empty value"
            selection = candidates.locator('input[type="checkbox"]')
            selection.uncheck()
            assert save_button.is_disabled(), "Save should be disabled when no fields are selected"
            selection.check()
            assert not save_button.is_disabled(), "Save should be enabled when a non-empty field is selected"
            save_button.click()
            panel.locator(".collect-save-status.saved").wait_for(state="visible", timeout=10_000)

            records_page = context.new_page()
            records_url = f"http://127.0.0.1:{form_server.server_port}/records"
            records_page.goto(records_url, wait_until="domcontentloaded")
            records_tab_id = worker.evaluate(
                "async (url) => (await chrome.tabs.query({})).find(tab => tab.url === url)?.id",
                records_url,
            )
            record_diagnostics = worker.evaluate("async tabId => { const p = await getResumeProfile(); return await chrome.tabs.sendMessage(tabId, {type: 'jatAutofillV119', profile: p.profile.profile, overwrite: false}); }", records_tab_id)
            records_result = worker.evaluate("tabId => autofillCurrentPage(tabId, false)", records_tab_id)
            assert record_diagnostics.get("filled", 0) >= 8, f"Extension did not fill both education and internship records: result={record_diagnostics}; worker={records_result}"
            assert any("教育经历：资料 2 条，页面识别 2 条，新增 0 条" in item
                       for item in records_result.get("recordDiagnostics", [])), \
                f"Service worker did not forward record diagnostics: {records_result.get('recordDiagnostics')}"
            added_reports = record_diagnostics.get("recordDiagnostics", [])
            assert any("教育经历：资料 2 条，页面识别 2 条，新增 1 条" in item for item in added_reports), f"Education add was not confirmed: {added_reports}"
            assert any("工作经历：资料 2 条，页面识别 2 条，新增 1 条" in item for item in added_reports), f"Work experience add was not confirmed: {added_reports}"
            assert any("实习经历：资料 2 条，页面识别 2 条，新增 1 条" in item for item in added_reports), f"Internship add was not confirmed: {added_reports}"
            assert any("获奖经历：资料 2 条，页面识别 2 条，新增 1 条" in item for item in added_reports), f"Awards add was not confirmed: {added_reports}"
            fields = record_diagnostics.get("diagnostics", [])
            assert any(field.get("module") == "education" and field.get("recordIndex") == 1 and field.get("label") == "学校名称" and field.get("status") in {"已填写", "跳过"} for field in fields), f"Education diagnostics did not identify the second profile row: {fields}"
            assert any(field.get("module") == "internships" and field.get("recordIndex") == 1 and field.get("label") == "公司名称" and field.get("status") in {"已填写", "跳过"} for field in fields), f"Internship diagnostics did not identify the second profile row: {fields}"
            assert any(field.get("module") == "experience" and field.get("recordIndex") == 1 and field.get("label") == "公司名称" and field.get("status") in {"已填写", "跳过"} for field in fields), f"Work diagnostics did not identify the second profile row: {fields}"
            assert any(field.get("module") == "basic" and field.get("label") == "性别" for field in fields), f"Personal information inherited a neighboring module scope: {fields}"
            assert any(field.get("module") == "job_intent" and field.get("label") == "工作经验" for field in fields), f"Job intent inherited work experience scope: {fields}"
            assert records_page.locator("#gender").input_value() == "男生", f"Gender portal option was not selected: {record_diagnostics.get('diagnostics')}"
            assert records_page.locator("#edu-start-year-1").input_value() == "2018", "First education start year was assigned to the wrong record"
            assert records_page.locator("#edu-start-month-1").input_value() == "1", "An existing complete education date should preserve its month"
            assert records_page.locator("#edu-end-year-1").input_value() == "2022", "First education end year was assigned to the wrong record"
            assert records_page.locator("#edu-end-month-1").input_value() == "6", "First education end month was not accepted"
            assert records_page.locator("#school-2").input_value() == "测试大学乙", "Second education record was not matched to its profile row"
            assert records_page.locator("#major-2").input_value() == "计算机乙", "Second education major custom dropdown was not selected"
            assert records_page.locator("#education-level-2").input_value() == "硕士", "Second education level was not matched to its profile row"
            assert records_page.locator("#highest-education").input_value() == "硕士研究生", f"Highest education portal option was not selected: {record_diagnostics.get('diagnostics')}"
            assert records_page.locator("#company-2").input_value() == "实习公司乙", "Second internship record was not matched to its profile row"
            assert records_page.locator("#intern-start-year-1").input_value() == "2016", "First internship start year was assigned to the wrong record"
            assert records_page.locator("#intern-start-month-1").input_value() == "5", "First internship start month was not accepted"
            assert records_page.locator("#intern-end-year-1").input_value() == "2018", "First internship end year was assigned to the wrong record"
            assert records_page.locator("#intern-end-month-1").input_value() == "7", "First internship end month was not accepted"
            assert records_page.locator("#work-company-1").input_value() == "工作公司甲", "Work experience record was not matched to its module"
            assert records_page.locator("#work-title-1").input_value() == "工作职位甲", f"Work title was not mapped within work experience: {record_diagnostics.get('diagnostics')}"
            assert records_page.locator("#work-duty-1").input_value() == "工作经历描述甲", "Work description was not mapped within work experience"
            assert records_page.locator("#work-company-2").input_value() == "工作公司乙", "Second work experience record was not matched by record index"
            assert records_page.locator("#work-title-2").input_value() == "工作职位乙", "Second work title was not matched by record index"
            assert records_page.locator("#work-duty-2").input_value() == "工作经历描述乙", "Second work description was not matched by record index"
            assert records_page.locator("#intern-work-2").input_value() == "实习经历描述乙", "Second internship content was not matched to its profile row"
            assert records_page.locator("#intern-start-year-2").input_value() == "2021", f"Second internship start year option was not selected: {record_diagnostics.get('diagnostics')}"
            assert records_page.locator("#intern-start-month-2").input_value() == "4", "Second internship start month option was not selected"
            assert records_page.locator("#intern-end-year-2").input_value() == "2022", "Second internship end year option was not selected"
            assert records_page.locator("#intern-end-month-2").input_value() == "10", "Second internship end month option was not selected"
            assert records_page.locator("#work-start-year-1").input_value() == "2017", "Work start year was mapped to the wrong date boundary"
            assert records_page.locator("#work-start-month-1").input_value() == "1", "A year-only profile date should default to month 1 and survive delayed portal options"
            assert records_page.locator("#work-end-year-1").input_value() == "2019", "Work end year was mapped to the wrong date boundary"
            assert records_page.locator("#work-end-month-1").input_value() == "8", "Work end month was mapped to the wrong date boundary"
            assert records_page.locator("#work-start-year-2").input_value() == "2020", "Second work start date was mapped to the wrong record"
            assert records_page.locator("#work-start-month-2").input_value() == "3", "A default month 1 should be replaced with the profile month even after the year is filled"
            assert records_page.locator("#edu-start-month-1").input_value() == "1", "A pre-existing complete date should remain unchanged"
            assert records_page.locator("#work-end-year-2").input_value() == "2023", "Second work end date was mapped to the wrong record"
            assert records_page.locator("#work-end-month-2").input_value() == "11", "Second work end month was mapped to the wrong record"
            assert records_page.locator("#edu-start-year-2").input_value() == "2022", "Second education start year option was not selected"
            assert records_page.locator("#edu-start-month-2").input_value() == "9", "Second education start month option was not selected"
            assert records_page.locator("#edu-end-year-2").input_value() == "2025", "Second education end year option was not selected"
            assert records_page.locator("#edu-end-month-2").input_value() == "6", "Second education end month option was not selected"
            assert records_page.locator("#project-description").input_value() == "项目摘要专用内容", f"Project description was not matched to the summary field: {records_result}"
            assert records_page.locator("#project-generic-content").input_value() == "", "Ambiguous project content label should remain unmatched"
            assert records_page.locator("#project-generic-duty").input_value() == "项目职责专用内容", "Project duty should map only to responsibility"
            assert records_page.locator("#project-time-range").input_value() == "", "A composite date range must not be inserted into a single text input"
            assert records_page.locator("#project-start-year").input_value() == "2022", "Project start year option was not selected"
            assert records_page.locator("#project-start-month").input_value() == "1", "Project start month option was not selected"
            assert records_page.locator("#project-end-year").input_value() == "2022", "Project end year option was not selected"
            assert records_page.locator("#project-end-month").input_value() == "12", "Project end month option was not selected"
            assert records_page.locator("#award-name-2").input_value() == "测试奖项乙", "Dynamic awards module did not add and fill the second row"
            assert records_page.locator("#award-date-1").input_value() == "2024-05", f"First award date was not matched: {record_diagnostics.get('diagnostics')}"
            assert records_page.locator("#award-date-2").input_value() == "2025-06", f"Second award date was not matched to its profile row: {record_diagnostics.get('diagnostics')}"
            assert records_page.locator("#self-evaluation").input_value() == profile["self_evaluation"], f"Self description was not matched to profile.self_evaluation: {record_diagnostics.get('diagnostics')}"
            assert records_page.locator("#language-1").input_value() == "英语", f"First language record was not matched: {record_diagnostics.get('diagnostics')}"
            assert records_page.locator("#language-proficiency-1").input_value() == "熟练", f"掌握程度 should prefer proficiency over level: {record_diagnostics.get('diagnostics')}"
            assert records_page.locator("#language-listening-1").input_value() == "良好", f"Language listening field was not matched: {record_diagnostics.get('diagnostics')}"
            assert records_page.locator("#language-reading-1").input_value() == "优秀", f"Language reading/writing field was not matched: {record_diagnostics.get('diagnostics')}"
            assert records_page.locator("#language-2").input_value() == "日语", f"Second language record was not matched: {record_diagnostics.get('diagnostics')}"
            assert records_page.locator("#language-proficiency-2").input_value() == "初级", f"Second language proficiency was not matched: {record_diagnostics.get('diagnostics')}"

            identity_page = context.new_page()
            identity_url = f"http://127.0.0.1:{form_server.server_port}/identity-in-work-context"
            identity_page.goto(identity_url, wait_until="domcontentloaded")
            identity_tab_id = worker.evaluate(
                "async (url) => (await chrome.tabs.query({})).find(tab => tab.url === url)?.id",
                identity_url,
            )
            identity_result = worker.evaluate("tabId => autofillCurrentPage(tabId, false)", identity_tab_id)
            identity_fields = identity_result.get("diagnostics", [])
            assert identity_page.locator("#misnested-id-number").input_value() == profile["basic"]["id_number"], \
                f"Identity number mapping was lost in a surrounding work section: {identity_result}"
            assert identity_page.locator("#misnested-age").input_value() == "36", \
                f"Age mapping was not generated from the basic profile: {identity_result}"
            assert all(any(field.get("module") == "basic" and field.get("label") == label
                           for field in identity_fields) for label in ("证件号码", "年龄")), \
                f"Personal identity fields inherited the surrounding work module: {identity_fields}"

            aria_date_page = context.new_page()
            aria_date_url = f"http://127.0.0.1:{form_server.server_port}/aria-dates"
            aria_date_page.goto(aria_date_url, wait_until="domcontentloaded")
            aria_date_tab_id = worker.evaluate(
                "async (url) => (await chrome.tabs.query({})).find(tab => tab.url === url)?.id",
                aria_date_url,
            )
            aria_date_result = worker.evaluate("tabId => autofillCurrentPage(tabId, false)", aria_date_tab_id)
            assert [aria_date_page.locator(f"#{name}").input_value() for name in
                    ("aria-start-year", "aria-start-month", "aria-end-year", "aria-end-month")] == ["2018", "9", "2022", "6"], \
                f"ARIA-labeled native date controls were not mapped: {aria_date_result}"

            split_date_page = context.new_page()
            split_date_url = f"http://127.0.0.1:{form_server.server_port}/split-dates"
            split_date_page.goto(split_date_url, wait_until="domcontentloaded")
            split_date_tab_id = worker.evaluate(
                "async (url) => (await chrome.tabs.query({})).find(tab => tab.url === url)?.id",
                split_date_url,
            )
            split_date_result = worker.evaluate("tabId => autofillCurrentPage(tabId, false)", split_date_tab_id)
            assert split_date_page.locator("input").evaluate_all("nodes => nodes.every(node => node.value === '')"), \
                f"Date controls split across separate components were paired unsafely: {split_date_result}"
            assert any("时间控件顺序无法确认" in field.get("reason", "") for field in split_date_result.get("diagnostics", [])), \
                f"Unverified date grouping was not reported: {split_date_result}"

            nested_page = context.new_page()
            nested_url = f"http://127.0.0.1:{form_server.server_port}/nested-label-control"
            nested_page.goto(nested_url, wait_until="domcontentloaded")
            nested_tab_id = worker.evaluate(
                "async (url) => (await chrome.tabs.query({})).find(tab => tab.url === url)?.id",
                nested_url,
            )
            nested_result = worker.evaluate("tabId => autofillCurrentPage(tabId, false)", nested_tab_id)
            assert nested_page.locator("#placeholder-name").input_value() == profile["basic"]["name"], \
                f"Value-based placeholder was treated as existing content: {nested_result}"
            assert nested_page.locator("#rejected-email").input_value() == "", \
                f"Controlled input reset was not detected: {nested_result}"
            assert any(field.get("label") == "邮箱" and field.get("status") == "失败" for field in nested_result.get("diagnostics", [])), \
                f"Controlled input reset was reported as successful: {nested_result}"

            collect_context_page = context.new_page()
            collect_context_url = f"http://127.0.0.1:{form_server.server_port}/collect-context"
            collect_context_page.goto(collect_context_url, wait_until="domcontentloaded")
            collect_context_page.locator("#collect-id-number").fill(profile["basic"]["id_number"])
            collect_context_tab_id = worker.evaluate(
                "async (url) => (await chrome.tabs.query({})).find(tab => tab.url === url)?.id",
                collect_context_url,
            )
            collected_context = worker.evaluate("tabId => collectPageProfileFields(tabId)", collect_context_tab_id)
            assert not any(field.get("label") == "证件号码" for field in collected_context.get("fields", [])), \
                f"Known basic profile data was miscollected into the work module: {collected_context}"
            unknown_record = next(field for field in collected_context.get("fields", []) if field.get("label") == "雇主简称")
            assert unknown_record.get("module") == "experience" and unknown_record.get("scope") == "module" \
                and unknown_record.get("recordIndex") == 0, \
                f"Unindexed collected data was incorrectly assigned to record 1: {unknown_record}"

            shadow_page = context.new_page()
            shadow_url = f"http://127.0.0.1:{form_server.server_port}/shadow-records"
            shadow_page.goto(shadow_url, wait_until="domcontentloaded")
            shadow_tab_id = worker.evaluate(
                "async (url) => (await chrome.tabs.query({})).find(tab => tab.url === url)?.id",
                shadow_url,
            )
            shadow_result = worker.evaluate("tabId => autofillCurrentPage(tabId, false)", shadow_tab_id)
            assert shadow_page.locator("jat-work-form").evaluate("node => node.shadowRoot.querySelector('#shadow-company-1').value") == "工作公司甲", \
                f"Open Shadow DOM module fields were not filled: {shadow_result}"
            assert shadow_page.locator("jat-work-form").evaluate("node => node.shadowRoot.querySelector('#shadow-company-2').value") == "工作公司乙", \
                f"Open Shadow DOM records were not added and mapped: {shadow_result}"

            custom_no_option_page = context.new_page()
            custom_no_option_url = f"http://127.0.0.1:{form_server.server_port}/custom-no-option"
            custom_no_option_page.goto(custom_no_option_url, wait_until="domcontentloaded")
            custom_no_option_tab_id = worker.evaluate(
                "async (url) => (await chrome.tabs.query({})).find(tab => tab.url === url)?.id",
                custom_no_option_url,
            )
            custom_no_option_result = worker.evaluate("tabId => autofillCurrentPage(tabId, false)", custom_no_option_tab_id)
            assert custom_no_option_page.locator("#no-option-gender").input_value() == "", \
                f"Failed custom option matching left an uncommitted search value: {custom_no_option_result}"

            missing_heading_page = context.new_page()
            missing_heading_url = f"http://127.0.0.1:{form_server.server_port}/records-no-heading"
            missing_heading_page.goto(missing_heading_url, wait_until="domcontentloaded")
            missing_heading_tab_id = worker.evaluate(
                "async (url) => (await chrome.tabs.query({})).find(tab => tab.url === url)?.id",
                missing_heading_url,
            )
            missing_heading_diagnostics = worker.evaluate(
                "async tabId => { const p = await getResumeProfile(); return await chrome.tabs.sendMessage(tabId, {type: 'jatAutofillV119', profile: p.profile.profile, overwrite: false}); }",
                missing_heading_tab_id,
            )
            assert any("教育经历：资料 2 条，页面识别 0 条，新增 0 条；页面未识别到模块标题" in item
                       for item in missing_heading_diagnostics.get("recordDiagnostics", [])), \
                f"Missing module title was not reported: {missing_heading_diagnostics.get('recordDiagnostics')}"

            no_add_page = context.new_page()
            no_add_url = f"http://127.0.0.1:{form_server.server_port}/records-no-add"
            no_add_page.goto(no_add_url, wait_until="domcontentloaded")
            no_add_tab_id = worker.evaluate(
                "async (url) => (await chrome.tabs.query({})).find(tab => tab.url === url)?.id",
                no_add_url,
            )
            no_add_diagnostics = worker.evaluate(
                "async tabId => { const p = await getResumeProfile(); return await chrome.tabs.sendMessage(tabId, {type: 'jatAutofillV119', profile: p.profile.profile, overwrite: false}); }",
                no_add_tab_id,
            )
            assert any("工作经历：资料 2 条，页面识别 1 条，新增 0 条；未找到唯一的模块内新增按钮" in item
                       for item in no_add_diagnostics.get("recordDiagnostics", [])), \
                f"Missing add control was not reported: {no_add_diagnostics.get('recordDiagnostics')}"

            records_page.evaluate("""() => {
              const wrapper = document.createElement('div');
              wrapper.className = 'Dropdown-container';
              const input = document.createElement('input');
              input.id = 'ambiguous-highest-education';
              input.setAttribute('aria-label', '最高学历');
              input.placeholder = '请选择';
              wrapper.append(input);
              document.body.append(wrapper);
              input.addEventListener('click', () => {
                const rect = input.getBoundingClientRect();
                for (let index = 0; index < 2; index += 1) {
                  const popup = document.createElement('div');
                  popup.style.cssText = `position:fixed;left:${rect.left}px;top:${rect.bottom}px;background:white;z-index:10000`;
                  for (const text of ['硕士', '本科']) {
                    const option = document.createElement('div');
                    option.textContent = text;
                    option.addEventListener('click', () => { input.value = text; popup.remove(); });
                    popup.append(option);
                  }
                  document.body.append(popup);
                }
              });
            }""")
            records_tab_id = worker.evaluate(
                "async (url) => (await chrome.tabs.query({})).find(tab => tab.url === url)?.id",
                records_url,
            )
            worker.evaluate("tabId => autofillCurrentPage(tabId, false)", records_tab_id)
            assert records_page.locator("#ambiguous-highest-education").input_value() == "", "Extension selected from ambiguous portal option groups"

            ambiguous_page = context.new_page()
            ambiguous_url = f"http://127.0.0.1:{form_server.server_port}/ambiguous-add"
            ambiguous_page.goto(ambiguous_url, wait_until="domcontentloaded")
            ambiguous_tab_id = worker.evaluate(
                "async (url) => (await chrome.tabs.query({})).find(tab => tab.url === url)?.id",
                ambiguous_url,
            )
            ambiguous_result = worker.evaluate("tabId => autofillCurrentPage(tabId, false)", ambiguous_tab_id)
            assert ambiguous_page.locator("article input").count() == 3, "Extension clicked an ambiguous add button"
            ambiguous_diagnostics = worker.evaluate("async tabId => { const p = await getResumeProfile(); return await chrome.tabs.sendMessage(tabId, {type: 'jatAutofillV119', profile: p.profile.profile, overwrite: false}); }", ambiguous_tab_id)
            assert ambiguous_page.locator("#ambiguous-row-2").count() == 0, "Extension clicked one of multiple ambiguous add buttons"
            assert any("未找到唯一的模块内新增按钮" in item for item in ambiguous_diagnostics.get("recordDiagnostics", [])), f"Ambiguous add buttons were not reported: {ambiguous_diagnostics.get('recordDiagnostics')}"

            large_page = context.new_page()
            large_url = f"http://127.0.0.1:{form_server.server_port}/large-form"
            large_page.goto(large_url, wait_until="domcontentloaded")
            large_tab_id = worker.evaluate(
                "async (url) => (await chrome.tabs.query({})).find(tab => tab.url === url)?.id",
                large_url,
            )
            started_at = time.monotonic()
            large_result = worker.evaluate("tabId => autofillCurrentPage(tabId, false)", large_tab_id)
            large_elapsed = time.monotonic() - started_at
            assert large_result.get("diagnostics"), f"Synthetic large form returned no field diagnostics: {large_result}"
            assert large_elapsed < 12.0, f"Synthetic 350-field form took {large_elapsed:.2f}s; DOM scanning regressed"

        with urllib.request.urlopen(f"{dashboard_url}/api/resume/profile/active", timeout=5) as response:
            active = json.loads(response.read().decode("utf-8"))
        custom_fields = active["profile"]["profile"].get("application_extra", {}).get("custom_fields", {})
        saved_values = [field.get("value") for field in custom_fields.values() if field.get("label") == "网申特别说明"]
        if "测试确认后保存" not in saved_values:
            raise AssertionError("Collected value did not round-trip into Dashboard storage")
    finally:
        if form_server is not None:
            form_server.shutdown()
            form_server.server_close()
        if helper is not None:
            helper.shutdown()
            helper.server_close()
        dashboard.terminate()
        try:
            dashboard.wait(timeout=5)
        except subprocess.TimeoutExpired:
            dashboard.kill()
            dashboard.wait(timeout=5)
        for name in ("chrome-profile", "extension", "app-data"):
            shutil.rmtree(tmp_path / name, ignore_errors=True)
        for suffix in ("", "-shm", "-wal"):
            try:
                (tmp_path / f"browser-e2e.sqlite3{suffix}").unlink(missing_ok=True)
            except OSError:
                pass
        shutil.rmtree(tmp_path / "agent-conversations", ignore_errors=True)
        for suffix in ("", "-shm", "-wal"):
            try:
                (tmp_path / f"agent-sessions.sqlite3{suffix}").unlink(missing_ok=True)
            except OSError:
                pass


def _launch_chrome(playwright: Playwright, profile_dir: Path, extension_dir: Path) -> BrowserContext:
    return playwright.chromium.launch_persistent_context(
        str(profile_dir),
        channel="chromium",
        headless=False,
        args=[
            f"--disable-extensions-except={extension_dir}",
            f"--load-extension={extension_dir}",
        ],
    )


def _extension_worker(context: BrowserContext):
    if context.service_workers:
        return context.service_workers[0]
    return context.wait_for_event("serviceworker", timeout=15_000)
