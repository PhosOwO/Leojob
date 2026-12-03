(() => {
  const docsKey = "jat.resumeStudio.docs.v2";
  const leftHost = document.querySelector("#applyParsedFields");
  const moduleButtons = document.querySelector("#applyModuleButtons");
  const moduleNavigation = document.querySelector("#applyModuleNavigation");
  const emptyState = document.querySelector("#applyResumeEmpty");
  const startState = document.querySelector("#applyStartState");
  const profileColumns = document.querySelector("#applyProfileColumns");
  const status = document.querySelector("#applyResumeStatus");
  const source = document.querySelector("#applyResumeSource");
  const confirmButton = document.querySelector("#applyConfirmResume");
  const resumeSelect = document.querySelector("#applyResumeSelect");
  if (!leftHost || !moduleButtons || !moduleNavigation) return;

  let profile = null;
  let sourceId = "manual-profile";
  let profileSavedAt = "";
  let profileSaveTimer = 0;
  let textareaResizeFrame = 0;
  let emptyRecognitionPending = false;
  let emptyRecognitionHadExisting = false;
  const candidateModules = new Set(["internships", "campus_experience", "computer_skills", "certificates", "family_members", "publications"]);

  leftHost.addEventListener("input", updateEmptyRecognitionConfirmation);
  leftHost.addEventListener("change", updateEmptyRecognitionConfirmation);

  function profileHasUserContent(value) {
    const ignoredKeys = new Set(["source_id", "source_name", "source_updated_at", "label", "module", "scope",
      "record_index", "source_host", "source_section", "collected_at", "id", "profile_id", "confirmed_at", "updated_at"]);
    const visit = (item, key = "") => {
      if (key.startsWith("_") || ignoredKeys.has(key)) return false;
      if (Array.isArray(item)) return item.some(child => visit(child));
      if (item && typeof item === "object") return Object.entries(item).some(([childKey, child]) => visit(child, childKey));
      return typeof item === "string" ? Boolean(item.trim()) : typeof item === "number" && Number.isFinite(item);
    };
    return visit(value);
  }

  function updateEmptyRecognitionConfirmation() {
    if (!emptyRecognitionPending) return;
    const hasContent = profileHasUserContent(profile);
    confirmButton.disabled = !hasContent;
    confirmButton.textContent = hasContent
      ? (emptyRecognitionHadExisting ? "确认并保存已有资料" : "确认并保存手动补充资料")
      : "确认并保存";
    setResumeStatus(hasContent
      ? "本次未识别到新字段；当前资料可保存，也可重新识别"
      : "本次未识别到字段；请重试识别或手动补充资料", "pending");
  }
  function normalizeProfileText(value) {
    const decoder = document.createElement("textarea");
    decoder.innerHTML = String(value ?? "");
    return decoder.value.normalize("NFKC").replace(/[\u200b-\u200d\u2060\ufeff\u00ad\ufffd]/g, "")
      .replace(/(?:\u00ef\u00bb\u00bf|\u00e2\u20ac[\u0080-\u2122]|\u00c3[\u0080-\u00bf])/g, "")
      .replace(/\r\n?/g, "\n").split("\n").map(line => line
        .replace(/^\s{0,3}#{1,6}\s+/, "").replace(/^\s*>+\s?/, "")
        .replace(/^\s*(?:[-+*]|\d+[.)]|\[[ xX]\])\s+/, "")
        .replace(/!?\[([^\]]*)\]\((https?:\/\/[^)]+)\)/g, (_match, label, url) => label ? `${label} (${url})` : url)
        .replace(/<a\b[^>]*\bhref\s*=\s*['"]([^'"]+)['"][^>]*>(.*?)<\/a>/gi, (_match, url, label) => `${label.replace(/<[^>]+>/g, "")} (${url})`)
        .replace(/(?<!\\)`{1,3}([^`]+)`{1,3}/g, "$1")
        .replace(/(?<!\\)(\*\*|__|~~)(?=\S)(.*?)\1/g, "$2")
        .replace(/(?<![\w\\])([*_])(?=\S)(.*?)\1(?!\w)/g, "$2")
        .replace(/<\/?(?:b|strong|i|em|u|del|s|code|span|br|li|p)(?:\s+[^>]*)?>/gi, " ")
        .replace(/^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$/, "")
        .replace(/^\s*\|(.+)\|\s*$/, (_match, cells) => cells.replace(/\s*\|\s*/g, " | "))
        .replace(/[\t ]+/g, " ").trim()).join("\n").trim();
  }
  const moduleTitles = { basic: "基本信息", job_intent: "求职意向", education: "教育经历", experience: "工作经历", internships: "实习经历", projects: "项目经历", language_skills: "外语能力", self_evaluation: "自我评价", awards: "获奖情况", campus_experience: "在校经历", computer_skills: "计算机技能", certificates: "资格证书", family_members: "家庭情况", publications: "论文期刊", hobbies: "兴趣爱好", patents: "专利", portfolio: "作品集", competitions: "竞赛", skills: "技能特长" };
  const groups = [
    {
      title: "基本信息", fields: [
        ["name", "姓名", "text", "", "basic.name"], ["pinyin_name", "姓名拼音", "text", "如 ZHANG SAN", "basic.pinyin_name"], ["former_name", "曾用名", "text", "", "basic.former_name"],
        ["gender", "性别", "select", ["男", "女", "其他"], "basic.gender"], ["birth_date", "出生日期", "date", "", "basic.birth_date"],
        ["ethnicity", "民族", "text", "", "basic.ethnicity"], ["political_status", "政治面貌", "text", "", "basic.political_status"],
        ["marital_status", "婚姻状况", "text", "", "basic.marital_status"], ["id_type", "证件类型", "text", "", "basic.id_type"],
        ["id_number", "证件号码", "text", "", "basic.id_number"], ["height_cm", "身高（厘米）", "number", "", "basic.height_cm"],
        ["weight_kg", "体重（公斤）", "number", "", "basic.weight_kg"], ["health_status", "健康状况", "text", "", "basic.health_status"],
        ["major_illness_history", "重大疾病史", "text", "", "basic.major_illness_history"], ["special_skills", "技能特长", "textarea", "", "basic.special_skills"],
        ["native_province", "籍贯（省）", "text", "", "basic.native_province"], ["native_city", "籍贯（市）", "text", "", "basic.native_city"], ["native_county", "籍贯（区县）", "text", "", "basic.native_county"],
        ["registered_province", "户口所在地（省）", "text", "", "basic.registered_province"], ["registered_city", "户口所在地（市）", "text", "", "basic.registered_city"], ["registered_county", "户口所在地（区县）", "text", "", "basic.registered_county"],
        ["hukou_type", "户口性质", "text", "", "basic.hukou_type"], ["exam_province", "高考生源地（省）", "text", "", "basic.exam_province"], ["exam_city", "高考生源地（市）", "text", "", "basic.exam_city"],
        ["family_address", "家庭住址", "textarea", "", "basic.family_address"], ["current_address", "现居住地", "textarea", "", "basic.current_address"],
        ["phone", "手机号码", "tel", "", "basic.phone"], ["email", "常用邮箱", "email", "", "basic.email"],
        ["recent_company", "最近公司", "text", "", "basic.recent_company"],
        ["emergency_name", "紧急联系人姓名", "text", "", "basic.emergency_name"], ["emergency_relation", "紧急联系人关系", "text", "", "basic.emergency_relation"],
        ["emergency_phone", "紧急联系人电话", "tel", "", "basic.emergency_phone"],
      ]
    },
    {
      title: "求职意向", fields: [
        ["work_years", "工作年限", "select", ["应届生", "在校生", "1年以内", "1-3年", "3-5年", "5-10年", "10年以上"], "job_intent.work_years"],
        ["employment_type", "求职类型", "select", ["全职", "实习", "兼职", "校招"], "job_intent.employment_type"], ["current_salary", "当前薪资", "text", "", "job_intent.current_salary"],
        ["available_date", "预计入职时间", "text", "", "job_intent.expected_start_date"],
        ["preferred_location", "期望工作城市", "text", "", "job_intent.preferred_location"], ["expected_salary", "期望薪资", "text", "单位：元", "job_intent.expected_salary"],
        ["relocation", "是否服从调剂", "text", "", "job_intent.relocation"], ["special_recruitment", "专项招聘类别", "text", "", "job_intent.special_category"],
      ]
    },
    {
      title: "教育经历", fields: [
        ["education_start", "就读开始时间", "month", "", "education.0.start_date"], ["education_end", "就读结束时间", "month", "", "education.0.end_date"],
        ["school", "学校名称", "text", "", "education.0.school"], ["major", "专业名称", "text", "", "education.0.major"],
        ["education_level", "学历", "select", ["博士", "硕士", "本科", "大专", "中专", "高中及以下"], "education.0.education_level"],
        ["highest_degree", "学位", "select", ["学士", "硕士", "博士", "其他"], "education.0.degree"],
        ["study_form", "学习形式", "text", "", "education.0.study_form"], ["graduation_month", "毕业时间", "text", "", "education.0.end_date"],
        ["education_college", "学院（院系）", "text", "", "education.0.college"], ["education_courses", "专业课程", "textarea", "", "education.0.courses"],
        ["research_direction", "研究方向", "textarea", "", "education.0.research_direction"], ["thesis", "毕业论文", "textarea", "", "education.0.thesis"],
        ["gpa", "成绩（GPA）", "text", "", "education.0.gpa"], ["major_rank", "专业排名", "text", "", "education.0.major_rank"],
        ["overseas_education", "是否为海外教育经历", "text", "", "education.0.overseas"], ["minor", "辅修 / 双学位专业", "text", "", "education.0.minor"],
        ["advisor", "导师姓名", "text", "", "education.0.advisor"], ["high_school", "高中毕业学校"],
      ]
    },
    {
      title: "工作经历", fields: [
        ["work_start", "开始时间", "month", "", "experience.0.start_date"], ["work_end", "结束时间", "month", "", "experience.0.end_date"],
        ["company", "公司名称", "text", "", "experience.0.company"], ["role", "职位名称", "text", "", "experience.0.role"],
        ["work_type", "工作类型", "text", "", "experience.0.work_type"], ["work_salary", "工资", "text", "单位：元", "experience.0.salary"],
        ["work_achievements", "工作内容", "textarea", "", "experience.0.achievements"], ["referee_name", "证明人姓名", "text", "", "experience.0.referee_name"],
        ["referee_role", "证明人职位", "text", "", "experience.0.referee_role"], ["referee_contact", "证明人联系方式", "tel", "", "experience.0.referee_contact"],
        ["leaving_reason", "离职原因", "textarea", "", "experience.0.leaving_reason"], ["subordinate_count", "下属人数", "number", "", "experience.0.subordinate_count"],
      ]
    },
    {
      title: "实习经历", fields: [
        ["internship_start", "开始时间", "month", "", "internships.0.start_date"], ["internship_end", "结束时间", "month", "", "internships.0.end_date"],
        ["internship_company", "公司名称", "text", "", "internships.0.company"], ["internship_role", "职位名称", "text", "", "internships.0.role"],
        ["internship_type", "实习类型", "text", "", "internships.0.work_type"], ["internship_salary", "工资", "text", "单位：元", "internships.0.salary"],
        ["internship_achievements", "实习内容", "textarea", "", "internships.0.achievements"], ["internship_referee", "证明人姓名", "text", "", "internships.0.referee_name"],
        ["internship_referee_role", "证明人职位", "text", "", "internships.0.referee_role"], ["internship_referee_contact", "证明人联系方式", "tel", "", "internships.0.referee_contact"],
        ["internship_leaving_reason", "离职原因", "textarea", "", "internships.0.leaving_reason"], ["internship_subordinates", "下属人数", "number", "", "internships.0.subordinate_count"],
      ]
    },
    {
      title: "项目经历", fields: [
        ["project_start", "开始时间", "month", "", "projects.0.start_date"], ["project_end", "结束时间", "month", "", "projects.0.end_date"],
        ["project_name", "项目名称", "text", "", "projects.0.name"], ["project_summary", "项目描述", "textarea", "", "projects.0.summary"],
        ["project_responsibility", "本人职责", "textarea", "", "projects.0.responsibility"], ["project_outcomes", "项目成果", "textarea", "", "projects.0.outcomes"],
        ["project_link", "项目链接", "url", "", "projects.0.link"],
      ]
    },
    {
      title: "在校经历", fields: [
        ["campus_start_date", "开始时间", "text", "", "campus_experience.0.start_date"], ["campus_end_date", "结束时间", "text", "", "campus_experience.0.end_date"],
        ["campus_type", "经历类型", "text", "", "campus_experience.0.experience_type"], ["campus_role", "职位", "text", "", "campus_experience.0.role"],
        ["campus_summary", "工作内容", "textarea", "", "campus_experience.0.summary"],
      ]
    },
    {
      title: "获奖情况", fields: [
        ["award_date", "获奖时间", "text", "", "awards.0.date"], ["award_name", "奖励名称", "text", "", "awards.0.name"],
        ["award_level", "奖励等级", "select", ["国家级", "省级", "校级", "院级", "其他"], "awards.0.level"], ["award_description", "奖励描述", "textarea", "", "awards.0.description"],
      ]
    },
    {
      title: "外语能力", fields: [
        ["foreign_language", "外语语种", "select", ["英语", "日语", "韩语", "法语", "德语", "其他"], "language_skills.0.language"], ["language_certificate", "证书名称", "text", "", "language_skills.0.certificate"],
        ["language_level", "英语水平", "text", "", "language_skills.0.level"], ["language_score", "成绩", "text", "", "language_skills.0.score"],
        ["language_proficiency", "掌握程度", "select", ["一般", "良好", "熟练", "精通"], "language_skills.0.proficiency"], ["listening_speaking", "听说能力", "select", ["一般", "良好", "熟练", "精通"], "language_skills.0.listening_speaking"],
        ["reading_writing", "读写能力", "select", ["一般", "良好", "熟练", "精通"], "language_skills.0.reading_writing"],
      ]
    },
    {
      title: "计算机技能", fields: [
        ["computer_skill_type", "技能类型", "text", "", "computer_skills.0.skill_type"], ["computer_proficiency", "掌握程度", "text", "", "computer_skills.0.proficiency"],
        ["computer_level", "计算机水平"],
      ]
    },
    {
      title: "资格证书", fields: [
        ["certificate_date", "获得时间", "text", "", "certificates.0.date"], ["certificate_name", "证书名称", "text", "", "certificates.0.name"],
        ["certificate_number", "证书编号", "text", "", "certificates.0.number"], ["certificate_description", "证书说明", "textarea", "", "certificates.0.description"],
      ]
    },
    { title: "家庭情况", fields: [] },
    {
      title: "论文期刊", fields: [
        ["publication_date", "发表时间", "text", "", "publications.0.date"], ["journal", "刊物名称", "text", "", "publications.0.journal"],
        ["journal_level", "刊物层级", "text", "", "publications.0.level"], ["publication_title", "论文名称", "text", "", "publications.0.title"],
        ["publication_description", "论文描述", "textarea", "", "publications.0.description"], ["author_role", "论文作者", "text", "", "publications.0.author_role"],
        ["impact_factor", "期刊影响因子", "text", "", "publications.0.impact_factor"], ["publication_link", "论文链接", "url", "", "publications.0.link"],
      ]
    },
    {
      title: "专利", fields: [
        ["patent_date", "发表时间", "text", "", "patents.0.date"], ["patent_name", "专利名称", "text", "", "patents.0.name"],
        ["patent_number", "专利编号", "text", "", "patents.0.number"], ["patent_type", "专利类型", "text", "", "patents.0.type"],
        ["patent_outcome", "专利成果", "textarea", "", "patents.0.outcome"],
      ]
    },
    { title: "自我评价", fields: [["self_evaluation", "自我评价", "textarea", "", "self_evaluation"]] },
    { title: "兴趣爱好", fields: [["hobbies", "兴趣爱好", "textarea", "", "hobbies"]] },
    {
      title: "作品集", fields: [
        ["portfolio_name", "作品名称", "text", "", "portfolio.0.name"], ["portfolio_link", "作品链接", "url", "", "portfolio.0.link"],
        ["portfolio_description", "描述", "textarea", "", "portfolio.0.description"],
      ]
    },
    {
      title: "竞赛", fields: [
        ["competition_name", "竞赛名称", "text", "", "competitions.0.name"], ["competition_time", "参与时间", "text", "", "competitions.0.time"],
        ["competition_details", "详情内容", "textarea", "", "competitions.0.details"],
      ]
    },
  ];

  const dropdownOptions = {
    "basic.gender": ["男", "女", "其他"],
    "basic.id_type": ["身份证", "护照", "港澳居民来往内地通行证", "台湾居民来往大陆通行证", "其他"],
    "job_intent.work_years": ["应届生", "在校生", "1年以内", "1-3年", "3-5年", "5-10年", "10年以上"],
    "job_intent.employment_type": ["全职", "实习", "兼职", "校招"],
    "job_intent.work_type": ["全职", "实习", "兼职", "校招"],
    "education.education_level": ["博士", "硕士", "本科", "大专", "中专", "高中及以下"],
    "education.degree": ["学士", "硕士", "博士", "其他"],
    "language_skills.language": ["英语", "日语", "韩语", "法语", "德语", "其他"],
    "language_skills.proficiency": ["一般", "良好", "熟练", "精通"],
    "language_skills.listening_speaking": ["一般", "良好", "熟练", "精通"],
    "language_skills.reading_writing": ["一般", "良好", "熟练", "精通"],
    "awards.level": ["国家级", "省级", "校级", "院级", "其他"],
  };
  const monthFields = new Set([
    "education.start_date", "education.end_date", "experience.start_date", "experience.end_date",
    "projects.start_date", "projects.end_date", "awards.date",
  ]);

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function renderExtra(values = {}, parsed = {}) {
    moduleButtons.replaceChildren();
    const active = new Set(parsed._activeModules || []);
    const hidden = new Set(parsed._hiddenModules || []);
    for (const key of candidateModules) {
      if (!hidden.has(key) && Array.isArray(parsed[key]) && parsed[key].some(row => Object.values(row || {}).some(value => String(value || "").trim()))) active.add(key);
    }
    parsed._activeModules = [...active];
    for (const [key, title] of Object.entries(moduleTitles)) {
      if (active.has(key) && !hidden.has(key)) continue;
      if (!hidden.has(key) && !candidateModules.has(key)) continue;
      const button = el("button", "apply-add-button", `＋ ${title}`);
      button.type = "button";
      button.addEventListener("click", () => {
        parsed._hiddenModules = (parsed._hiddenModules || []).filter(module => module !== key);
        parsed._activeModules = [...new Set([...(parsed._activeModules || []), key])];
        parsed._activeModule = key;
        if (candidateModules.has(key)) {
          if (!Array.isArray(parsed[key])) parsed[key] = [];
          if (!parsed[key].length) parsed[key].push({});
        }
        profile = parsed;
        persistProfileCache();
        renderParsed(parsed);
        renderExtra(values, parsed);
      });
      moduleButtons.append(button);
    }
    moduleButtons.hidden = moduleButtons.childElementCount === 0;
    moduleButtons.closest(".apply-module-shelf").hidden = moduleButtons.hidden;
  }

  function currentExtra() {
    const values = { ...(profile?.application_extra || {}), ...loadExtra() };
    values.family_members = profile?.family_members || values.family_members || [];
    values.custom_fields = profile?.application_extra?.custom_fields || values.custom_fields || {};
    return values;
  }

  function extraStorageKey() { return `jat.applicationSupplement.v1:${sourceId}`; }
  function profileStorageKey() { return `jat.oneClickApply.profile.v2:${sourceId}`; }

  function readProfileCacheEntry(doc) {
    try {
      const cached = JSON.parse(localStorage.getItem(profileStorageKey()) || "null");
      return cached?.source_updated_at === String(doc.updatedAt || "") ? cached : null;
    } catch (_) { return null; }
  }

  function persistProfileCache(value = profile) {
    return persistProfileCacheFor(value, sourceId);
  }

  function persistProfileCacheFor(value, targetSourceId) {
    if (!value || !targetSourceId || targetSourceId === "manual-profile") return false;
    try {
      localStorage.setItem(`jat.oneClickApply.profile.v2:${targetSourceId}`, JSON.stringify({
        source_updated_at: String(value.source_updated_at || ""),
        saved_at: profileSavedAt,
        profile: value,
      }));
      return true;
    } catch (_) { return false; }
  }

  function setWorkspaceMode(hasProfile) {
    startState.hidden = hasProfile;
    profileColumns.hidden = !hasProfile;
    if (hasProfile) resizeVisibleTextareas();
  }

  function usableResumeDocuments(docs) {
    return (docs.items || []).filter(doc => {
      const markdown = String(doc.markdown || "").trim();
      return markdown && markdown !== "# 姓名\n手机 | 邮箱\n## 教育背景\n## 实习经历"
        && !(markdown.includes("zhangming@example.com") && markdown.includes("华中科技大学"));
    });
  }

  function populateResumeSelect(docs) {
    const items = usableResumeDocuments(docs);
    const storedId = localStorage.getItem("jat.oneClickApply.selectedResumeId") || "";
    const preferredId = items.some(doc => doc.id === storedId) ? storedId : "";
    resumeSelect.replaceChildren(new Option(items.length ? "选择简历" : "未上传简历", ""));
    for (const doc of items) {
      const label = `${doc.name || "未命名简历"}${doc.id === docs.activeId ? "（当前选中）" : ""}`;
      resumeSelect.add(new Option(label, doc.id));
    }
    resumeSelect.value = preferredId;
    if (preferredId) localStorage.setItem("jat.oneClickApply.selectedResumeId", preferredId);
    return preferredId;
  }

  function loadExtra() {
    try { return JSON.parse(localStorage.getItem(extraStorageKey()) || "{}"); } catch (_) { return {}; }
  }

  let fieldControlId = 0;

  function fieldInputId() { fieldControlId += 1; return `apply-field-input-${fieldControlId}`; }

  function removeFieldButton(label, onClick) {
    const button = el("button", "apply-remove-field", "×");
    button.type = "button";
    button.title = `删除${label}`;
    button.setAttribute("aria-label", `删除${label}`);
    button.addEventListener("click", onClick);
    return button;
  }

  function hideParsedField(parsed, section, key, path, scope, recordIndex) {
    parsed._hiddenFields = [...new Set([...(parsed._hiddenFields || []), path])];
    setPath(parsed, path, "");
    if (scope === "module") {
      parsed._moduleFields = (parsed._moduleFields || []).filter(item => item !== `${section.key}.${key}`);
      parsed._extraFields = (parsed._extraFields || []).filter(item => item !== path && item !== `${section.key}.0.${key}`);
      const value = parsed[section.key];
      const rows = Array.isArray(value) ? value : [];
      rows.forEach((_, index) => {
        const rowPath = `${section.key}.${index}.${key}`;
        setPath(parsed, rowPath, "");
        parsed._hiddenFields.push(rowPath);
      });
      parsed._hiddenFields = [...new Set(parsed._hiddenFields)];
    } else if (scope === "record") {
      parsed._recordFields = (parsed._recordFields || []).filter(item => item !== path);
    }
    profile = parsed;
    renderParsed(parsed);
    renderExtra({}, parsed);
    scheduleProfileSave();
  }

  function addParsedField(group, label, value, path) {
    const field = el("div", "apply-field");
    const labelRow = el("div", "apply-field-label-row");
    const inputId = fieldInputId();
    const labelNode = el("label", "apply-field-label", label);
    labelNode.htmlFor = inputId;
    labelRow.append(labelNode, removeFieldButton(label, () => {
      const parts = path.split(".");
      const key = parts.at(-1);
      const sectionKey = parts[0];
      const section = { key: sectionKey };
      const moduleField = (profile._moduleFields || []).includes(`${sectionKey}.${key}`);
      const isRecordScoped = parts.length > 2 && !["basic", "job_intent"].includes(sectionKey) && !moduleField;
      hideParsedField(profile, section, key, path, isRecordScoped ? "record" : "module", Number(parts[1]) || 0);
    }));
    field.append(labelRow);
    const longText = /内容|描述|职责|成果|自我评价|课程|方向|论文|补充/.test(label);
    const optionKey = path.replace(/\.\d+\./g, ".");
    const options = dropdownOptions[optionKey];
    const input = options ? document.createElement("select") : longText ? document.createElement("textarea") : document.createElement("input");
    if (longText) input.rows = 1;
    if (options) {
      input.add(new Option("请选择", ""));
      const choices = value && !options.includes(String(value)) ? [...options, String(value)] : options;
      choices.forEach(option => input.add(new Option(option, option)));
    }
    if (!longText && !options) {
      const monthValue = String(value || "").replace(/[./]/g, "-").slice(0, 7);
      input.type = path === "basic.birth_date" && (!value || /^\d{4}-\d{2}-\d{2}$/.test(String(value))) ? "date"
        : monthFields.has(optionKey) && value !== "至今" && (!value || /^\d{4}-\d{2}$/.test(monthValue)) ? "month"
          : /(?:^|\.)email$/.test(path) ? "email" : /(?:^|\.)(?:phone|emergency_phone|referee_contact)$/.test(path) ? "tel" : "text";
    }
    input.id = inputId;
    const displayValue = Array.isArray(value) ? value.join("、") : value || "";
    input.value = input.type === "month" ? String(displayValue).replace(/[./]/g, "-").slice(0, 7) : normalizeProfileText(displayValue);
    input.placeholder = "简历中未识别";
    input.dataset.profilePath = path;
    const updateValue = () => {
      const nextValue = normalizeProfileText(input.value);
      setPath(profile, path, /\.(?:bullets|links)$/.test(path) ? nextValue.split(/\n|、/).map(part => part.trim()).filter(Boolean) : nextValue);
      if (longText) resizeTextarea(input);
      scheduleProfileSave();
      if (path === "basic.birth_date") updateDerivedAge(group.closest(".apply-field-group"));
    };
    input.addEventListener(options ? "change" : "input", updateValue);
    if (longText) input.addEventListener("paste", () => requestAnimationFrame(() => resizeTextarea(input)));
    field.append(input);
    group.append(field);
    if (longText) resizeTextarea(input);
  }

  function resizeTextarea(textarea) {
    const maxHeight = 280;
    textarea.style.height = "auto";
    const contentHeight = textarea.scrollHeight;
    const targetHeight = Math.min(contentHeight, maxHeight);
    textarea.style.height = `${targetHeight}px`;
    textarea.style.overflowY = contentHeight > maxHeight ? "auto" : "hidden";
  }

  function resizeVisibleTextareas() {
    if (textareaResizeFrame) cancelAnimationFrame(textareaResizeFrame);
    textareaResizeFrame = requestAnimationFrame(() => {
      textareaResizeFrame = 0;
      leftHost.querySelectorAll("textarea").forEach(resizeTextarea);
    });
  }

  window.addEventListener("resize", resizeVisibleTextareas, { passive: true });

  function updateDerivedAge(section) {
    const value = section?.querySelector('[data-profile-path="basic.birth_date"]')?.value;
    const ageInput = section?.querySelector("[data-derived-age]");
    if (!ageInput) return;
    const birth = new Date(value);
    if (!value || Number.isNaN(birth.getTime())) return;
    const today = new Date();
    let age = today.getFullYear() - birth.getFullYear();
    if (today.getMonth() < birth.getMonth() || (today.getMonth() === birth.getMonth() && today.getDate() < birth.getDate())) age -= 1;
    if (age >= 0 && age < 130) {
      ageInput.value = String(age);
      if (profile?.basic) profile.basic.age = String(age);
    }
  }

  function renderParsed(parsed) {
    leftHost.replaceChildren();
    const sections = [
      { key: "basic", title: "基本信息", labels: { name: "姓名", pinyin_name: "姓名拼音", former_name: "曾用名", gender: "性别", birth_date: "出生日期", ethnicity: "民族", political_status: "政治面貌", marital_status: "婚姻状况", id_type: "证件类型", id_number: "证件号码", height_cm: "身高", weight_kg: "体重", health_status: "健康状况", recent_company: "最近公司", major_illness_history: "重大疾病史", special_skills: "技能特长", email: "邮箱", phone: "手机号码", city: "当前所在地", website: "个人主页", native_place: "籍贯", native_province: "籍贯（省）", native_city: "籍贯（市）", native_county: "籍贯（区县）", hukou: "户籍", hukou_type: "户口性质", registered_province: "户口所在地（省）", registered_city: "户口所在地（市）", registered_county: "户口所在地（区县）", source_place: "生源地", exam_province: "高考生源地（省）", exam_city: "高考生源地（市）", family_address: "家庭住址", current_address: "现居住地", mailing_address: "通信地址", emergency_name: "紧急联系人", emergency_relation: "联系人关系", emergency_phone: "联系人电话" } },
      { key: "job_intent", title: "求职意向", labels: { target_role: "意向岗位", work_years: "工作年限", employment_type: "求职类型", current_salary: "当前薪资", expected_start_date: "预计入职时间", preferred_location: "期望城市", expected_salary: "期望薪资", relocation: "是否服从调剂", special_category: "专项招聘类别" } },
      { key: "education", title: "教育经历", labels: { start_date: "开始时间", end_date: "结束时间", time_range: "就读时间", education_level: "学历", degree: "学位", school: "学校名称", college: "学院（院系）", major: "专业名称", study_form: "学习形式", courses: "专业课程", research_direction: "研究方向", thesis: "毕业论文", gpa: "成绩（GPA）", major_rank: "专业排名", overseas: "海外教育经历", minor: "辅修 / 双学位专业", advisor: "导师" } },
      { key: "experience", title: "工作经历", labels: { start_date: "开始时间", end_date: "结束时间", time_range: "起止时间", work_type: "工作类型", company: "公司名称", department: "部门", salary: "当前薪资", role: "职位名称", location: "地点", achievements: "工作职责／成果／内容", referee_name: "证明人", referee_role: "证明人职位", referee_contact: "证明人联系方式", leaving_reason: "离职原因", subordinate_count: "下属人数" } },
      { key: "internships", title: "实习经历", labels: { start_date: "开始时间", end_date: "结束时间", time_range: "起止时间", work_type: "实习类型", company: "公司名称", department: "部门", salary: "工资", role: "职位名称", location: "地点", achievements: "实习内容", summary: "实习内容", referee_name: "证明人", referee_role: "证明人职位", referee_contact: "证明人联系方式", leaving_reason: "离职原因", subordinate_count: "下属人数" } },
      { key: "projects", title: "项目经历", labels: { start_date: "开始时间", end_date: "结束时间", time_range: "起止时间", role: "职位", name: "项目名称", summary: "项目描述", responsibility: "项目职责", outcomes: "项目成果", link: "项目链接", bullets: "项目要点", links: "链接" } },
      { key: "campus_experience", title: "在校经历", labels: { start_date: "开始时间", end_date: "结束时间", experience_type: "经历类型", role: "职位", summary: "工作内容" } },
      { key: "awards", title: "获奖情况", labels: { date: "获奖时间", name: "奖励名称", level: "奖励等级", description: "奖励描述" } },
      { key: "language_skills", title: "外语能力", labels: { language: "语言类型", certificate: "证书名称", level: "英语水平", score: "成绩", proficiency: "掌握程度", listening_speaking: "听说能力", reading_writing: "读写能力" } },
      { key: "computer_skills", title: "计算机技能", labels: { skill_type: "技能类型", proficiency: "掌握程度", details: "技能详情" } },
      { key: "certificates", title: "资格证书", labels: { date: "获得时间", name: "证书名称", number: "证书编号", description: "证书说明" } },
      { key: "family_members", title: "家庭情况", labels: { name: "姓名", relation: "关系", birth_date: "出生日期", phone: "电话", company: "公司", role: "职位", political_status: "政治面貌" } },
      { key: "publications", title: "论文期刊", labels: { date: "发表时间", journal: "刊物名称", level: "刊物层级", title: "论文名称", description: "论文描述", author_role: "作者身份", impact_factor: "期刊影响因子", link: "论文链接" } },
      { key: "patents", title: "专利", labels: { date: "发表时间", name: "专利名称", number: "专利编号", type: "专利类型", outcome: "专利成果" } },
      { key: "self_evaluation", title: "自我评价", labels: { self_evaluation: "自我评价" }, single: true },
      { key: "hobbies", title: "兴趣爱好", labels: { hobbies: "兴趣爱好" }, single: true },
      { key: "portfolio", title: "作品集", labels: { name: "作品名称", link: "作品链接", description: "描述" } },
      { key: "competitions", title: "竞赛", labels: { name: "竞赛名称", time: "参与时间", details: "详情内容" } },
      { key: "skills", title: "技能特长", labels: { category: "类别", text: "技能内容" } },
    ];
    const alwaysVisible = new Set(["basic", "job_intent", "education", "experience", "projects", "language_skills", "self_evaluation", "awards"]);
    const hasContent = section => {
      const value = parsed[section.key];
      if (section.single) return Boolean(String(value || "").trim());
      const rows = Array.isArray(value) ? value : value && typeof value === "object" ? [value] : [];
      return rows.some(row => row && typeof row === "object" && Object.values(row).some(item => String(item || "").trim()));
    };
    for (const key of candidateModules) {
      if (hasContent({ key, single: false }) && !(parsed._activeModules || []).includes(key)) parsed._activeModules = [...(parsed._activeModules || []), key];
    }
    const hiddenModules = new Set(parsed._hiddenModules || []);
    const availableSections = sections.filter(section => !hiddenModules.has(section.key)
      && (alwaysVisible.has(section.key) || hasContent(section) || (parsed._activeModules || []).includes(section.key)));
    if (!availableSections.some(section => section.key === parsed._activeModule)) parsed._activeModule = "basic";
    moduleNavigation.replaceChildren();
    availableSections.forEach(section => {
      const selected = section.key === parsed._activeModule;
      const button = el("button", `apply-module-nav-item${selected ? " is-current" : ""}`);
      button.type = "button";
      button.setAttribute("aria-current", selected ? "page" : "false");
      const label = el("span", "", section.title);
      button.append(label);
      if (hasContent(section)) button.append(el("span", "apply-module-recognized", "已识别"));
      button.addEventListener("click", () => {
        syncVisibleProfileEdits();
        parsed._activeModule = section.key;
        profile = parsed;
        renderParsed(parsed);
        renderExtra({}, parsed);
        scheduleProfileSave();
      });
      moduleNavigation.append(button);
    });
    let count = 0;
    for (const section of sections) {
      if (section.key !== parsed._activeModule) continue;
      const sectionValue = parsed[section.key];
      const rows = section.single ? [{ [section.key]: sectionValue || "" }]
        : ["basic", "job_intent"].includes(section.key) ? [sectionValue && typeof sectionValue === "object" ? sectionValue : {}]
          : Array.isArray(sectionValue) ? sectionValue : sectionValue && typeof sectionValue === "object" ? [sectionValue] : [];
      const isAlwaysVisible = alwaysVisible.has(section.key);
      if (!rows.length && !isAlwaysVisible) continue;
      const wrapper = el("section", "apply-field-group");
      const repeated = !["basic", "job_intent", "self_evaluation", "hobbies"].includes(section.key);
      const heading = el("div", "apply-module-heading");
      const titleGroup = el("div", "apply-module-title-actions");
      titleGroup.append(el("h3", "apply-group-title", section.title));
      heading.append(titleGroup);
      const headingActions = el("div", "apply-module-actions");
      if (repeated) {
        const recordLabel = { education: "添加教育经历", experience: "添加工作经历", internships: "添加实习经历", projects: "添加项目经历", awards: "添加记录", language_skills: "添加记录", campus_experience: "添加在校经历", computer_skills: "添加记录", certificates: "添加记录", family_members: "添加家庭成员", publications: "添加记录" }[section.key] || "添加记录";
        const addRecord = el("button", "apply-add-button apply-add-record apply-add-record-icon", "＋");
        addRecord.type = "button";
        addRecord.setAttribute("aria-label", recordLabel);
        addRecord.title = recordLabel;
        addRecord.addEventListener("click", () => {
          if (!Array.isArray(parsed[section.key])) parsed[section.key] = [];
          parsed[section.key].push({});
          profile = parsed;
          renderParsed(parsed);
          renderExtra({}, parsed);
          scheduleProfileSave();
        });
        headingActions.append(addRecord);
      }
      const removeModule = removeFieldButton(`${section.title}模块`, () => {
        parsed._hiddenModules = [...new Set([...(parsed._hiddenModules || []), section.key])];
        parsed._activeModules = (parsed._activeModules || []).filter(module => module !== section.key);
        parsed._activeModule = availableSections.find(item => item.key !== section.key)?.key || "basic";
        profile = parsed;
        renderParsed(parsed);
        renderExtra({}, parsed);
        scheduleProfileSave();
      });
      removeModule.classList.add("apply-remove-module");
      headingActions.append(removeModule);
      heading.append(headingActions);
      wrapper.append(heading);
      const priorCount = count;
      const moduleFields = new Set(parsed._moduleFields || []);
      const recordFields = parsed._recordFields || [];
      rows.forEach((row, index) => {
        const grid = el("div", "apply-fields-grid apply-parsed-grid");
        const isRepeatRecord = repeated && !["basic", "job_intent"].includes(section.key) && !section.single;
        if (isRepeatRecord) {
          const compactRecord = ["skills", "language_skills", "awards"].includes(section.key);
          const recordHeadingNode = el("div", compactRecord ? "apply-record-actions" : "apply-record-heading");
          if (!compactRecord) recordHeadingNode.append(el("span", "", recordHeading(section, row)));
          const removeRecord = removeFieldButton(`${recordHeading(section, row)}记录`, () => {
            if (!Array.isArray(parsed[section.key])) return;
            parsed[section.key].splice(index, 1);
            const recordPrefix = `${section.key}.`;
            parsed._recordFields = (parsed._recordFields || []).flatMap(path => {
              const match = path.match(new RegExp(`^${section.key}\\.(\\d+)\\.(.+)$`));
              if (!match) return [path];
              const oldIndex = Number(match[1]);
              return oldIndex === index ? [] : [`${recordPrefix}${oldIndex > index ? oldIndex - 1 : oldIndex}.${match[2]}`];
            });
            parsed._hiddenFields = (parsed._hiddenFields || []).flatMap(path => {
              const match = path.match(new RegExp(`^${section.key}\\.(\\d+)\\.(.+)$`));
              if (!match) return [path];
              const oldIndex = Number(match[1]);
              return oldIndex === index ? [] : [`${recordPrefix}${oldIndex > index ? oldIndex - 1 : oldIndex}.${match[2]}`];
            });
            const customFields = parsed.application_extra?.custom_fields || {};
            Object.entries(customFields).forEach(([id, item]) => {
              if (item?.module !== section.key) return;
              if (item.scope === "record") {
                const oldIndex = Number(item.record_index) || 0;
                if (oldIndex === index) delete customFields[id];
                else if (oldIndex > index) item.record_index = oldIndex - 1;
                return;
              }
              const values = item.values || {};
              const shifted = {};
              Object.entries(values).forEach(([oldKey, value]) => {
                const oldIndex = Number(oldKey);
                if (oldIndex === index) return;
                shifted[String(oldIndex > index ? oldIndex - 1 : oldIndex)] = value;
              });
              item.values = shifted;
            });
            profile = parsed;
            renderParsed(parsed);
            renderExtra({}, parsed);
            scheduleProfileSave();
          });
          removeRecord.classList.add("apply-remove-record");
          recordHeadingNode.append(removeRecord);
          grid.append(recordHeadingNode);
        }
        const fieldOrder = {
          basic: ["name", "pinyin_name", "former_name", "gender", "birth_date", "age", "id_type", "id_number", "phone", "email", "city", "website", "ethnicity", "political_status", "marital_status", "height_cm", "weight_kg", "health_status", "major_illness_history", "special_skills", "native_place", "native_province", "native_city", "native_county", "hukou", "hukou_type", "registered_province", "registered_city", "registered_county", "source_place", "exam_province", "exam_city", "family_address", "current_address", "mailing_address", "emergency_name", "emergency_relation", "emergency_phone", "recent_company"],
          job_intent: ["target_role", "employment_type", "work_years", "current_salary", "expected_salary", "expected_start_date", "preferred_location", "relocation", "special_category"],
          education: ["school", "college", "major", "education_level", "degree", "study_form", "start_date", "end_date", "time_range", "overseas", "minor", "courses", "research_direction", "thesis", "gpa", "major_rank", "advisor", "summary"],
          experience: ["company", "department", "role", "work_type", "location", "start_date", "end_date", "time_range", "salary", "achievements", "summary", "referee_name", "referee_role", "referee_contact", "leaving_reason", "subordinate_count"],
          projects: ["name", "role", "start_date", "end_date", "time_range", "summary", "responsibility", "outcomes", "link", "bullets", "links"],
          language_skills: ["language", "level", "certificate", "score", "proficiency", "listening_speaking", "reading_writing"],
          awards: ["name", "level", "date", "description"],
          campus_experience: ["experience_type", "role", "start_date", "end_date", "summary"],
          internships: ["company", "department", "role", "work_type", "location", "start_date", "end_date", "time_range", "salary", "achievements", "summary", "referee_name", "referee_role", "referee_contact", "leaving_reason", "subordinate_count"],
          computer_skills: ["skill_type", "proficiency", "details"],
          certificates: ["name", "number", "date", "description"],
          family_members: ["name", "relation", "birth_date", "phone", "company", "role", "political_status"],
          publications: ["title", "author_role", "journal", "level", "date", "impact_factor", "link", "description"],
          patents: ["name", "type", "number", "date", "outcome"],
          portfolio: ["name", "link", "description"],
          competitions: ["name", "time", "details"],
          skills: ["category", "text"],
        }[section.key] || [];
        const fields = Object.entries(section.labels).sort(([left], [right]) => {
          const explicitOrder = key => {
            const path = ["basic", "job_intent"].includes(section.key) ? `${section.key}.${key}` : `${section.key}.${index}.${key}`;
            const moduleIndex = (parsed._moduleFields || []).indexOf(`${section.key}.${key}`);
            const recordIndex = (parsed._recordFields || []).indexOf(path);
            return moduleIndex >= 0 ? moduleIndex : recordIndex >= 0 ? moduleIndex + (parsed._moduleFields || []).length + recordIndex : -1;
          };
          const leftAdded = explicitOrder(left);
          const rightAdded = explicitOrder(right);
          if ((leftAdded >= 0) !== (rightAdded >= 0)) return leftAdded >= 0 ? 1 : -1;
          if (leftAdded >= 0 && rightAdded >= 0) return leftAdded - rightAdded;
          const leftIndex = fieldOrder.indexOf(left);
          const rightIndex = fieldOrder.indexOf(right);
          return (leftIndex < 0 ? 100 : leftIndex) - (rightIndex < 0 ? 100 : rightIndex);
        });
        for (const [key, label] of fields) {
          if (key === "time_range" && row?.start_date && row?.end_date) continue;
          const path = ["basic", "job_intent"].includes(section.key) ? `${section.key}.${key}`
            : section.single ? section.key : `${section.key}.${index}.${key}`;
          if ((parsed._hiddenFields || []).includes(path)) continue;
          const moduleFieldKey = `${section.key}.${key}`;
          const legacyModuleField = (parsed._extraFields || []).includes(path) || (parsed._extraFields || []).includes(`${section.key}.0.${key}`);
          const moduleFieldAdded = moduleFields.has(moduleFieldKey) || legacyModuleField;
          const recordFieldAdded = recordFields.includes(path);
          let fieldValue = section.key === "experience" && key === "achievements"
            ? row?.achievements || row?.summary : row?.[key];
          if (section.key === "projects" && key === "links" && Array.isArray(fieldValue) && row?.link) {
            const canonicalLink = String(row.link).trim().toLowerCase();
            const uniqueLinks = [...new Set(fieldValue.map(value => String(value || "").trim()).filter(Boolean))];
            const additionalLinks = uniqueLinks.filter(value => value.toLowerCase() !== canonicalLink);
            if (!additionalLinks.length) continue;
            fieldValue = additionalLinks;
          }
          if (!String(fieldValue || "").trim() && !moduleFieldAdded && !recordFieldAdded) continue;
          addParsedField(grid, label, fieldValue, path);
          count += 1;
        }
        if (section.key === "basic") {
          const age = el("div", "apply-field apply-derived-field");
          age.append(el("span", "apply-field-label", "年龄"));
          const ageInput = document.createElement("input");
          ageInput.type = "number";
          ageInput.min = "0";
          ageInput.max = "129";
          ageInput.placeholder = "可手动输入";
          ageInput.dataset.derivedAge = "";
          ageInput.value = parsed.basic.age || "";
          ageInput.addEventListener("input", () => {
            parsed.basic.age = ageInput.value;
            profile = parsed;
            scheduleProfileSave();
          });
          age.append(ageInput);
          grid.append(age);
          updateDerivedAge(wrapper);
        }
        renderCustomFields(parsed, section, index, grid);
        if (isRepeatRecord) {
          const recordAddField = el("button", "apply-add-button apply-record-add-field", "＋ 添加字段");
          recordAddField.type = "button";
          recordAddField.setAttribute("aria-label", `${recordHeading(section, row)}添加记录字段`);
          recordAddField.addEventListener("click", () => showFieldPicker(grid, section, parsed, "record", index));
          grid.append(recordAddField);
        }
        if (grid.childElementCount) wrapper.append(grid);
      });
      if (!repeated) {
        const addField = el("button", "apply-add-button apply-module-add-field", "＋ 添加字段");
        addField.type = "button";
        addField.setAttribute("aria-label", `${section.title}添加字段`);
        addField.addEventListener("click", () => showFieldPicker(wrapper, section, parsed, "module"));
        wrapper.append(addField);
      }
      if (count > priorCount || isAlwaysVisible || candidateModules.has(section.key)) leftHost.append(wrapper);
    }
    emptyState.hidden = count > 0;
    confirmButton.disabled = !profile;
    resizeVisibleTextareas();
    return count;
  }

  function recordHeading(section, row) {
    const name = ({ education: row?.school, experience: row?.company, internships: row?.company, projects: row?.name, language_skills: row?.language, awards: row?.name, certificates: row?.name, family_members: row?.name, publications: row?.title, campus_experience: row?.role, computer_skills: row?.skill_type })[section.key] || row?.name || row?.title || "";
    if (name) return name;
    return row?.time_range || [row?.start_date, row?.end_date].filter(Boolean).join(" – ") || "未命名记录";
  }

  function showFieldPicker(wrapper, section, parsed, scope = "module", recordIndex = 0) {
    if (wrapper.querySelector(".apply-field-picker")) return;
    const picker = el("div", "apply-field-picker");
    const group = groups.find(item => item.fields.some(field => field[4]?.startsWith(`${section.key}.`)))
      || groups.find(item => item.title === section.title);
    const rowsValue = parsed[section.key];
    const records = Array.isArray(rowsValue) ? rowsValue : [rowsValue && typeof rowsValue === "object" ? rowsValue : {}];
    const collectedCustomFields = Object.values(parsed.application_extra?.custom_fields || {})
      .filter(item => (!item?.module || item.module === section.key || (section.key === "basic" && item.module === "other")) && item?.label)
      .map(item => normalizeProfileText(item.label).normalize("NFKC").toLocaleLowerCase().replace(/[\s\u3000\p{P}\p{S}]/gu, ""));
    const known = (group?.fields || []).filter(field => {
      if (!field[4]) return false;
      const normalizedPresetLabel = normalizeProfileText(field[1]).normalize("NFKC").toLocaleLowerCase().replace(/[\s\u3000\p{P}\p{S}]/gu, "");
      if (collectedCustomFields.includes(normalizedPresetLabel)) return false;
      const key = field[4].split(".").at(-1);
      const moduleField = `${section.key}.${key}`;
      const moduleAdded = (parsed._moduleFields || []).includes(moduleField)
        || (parsed._extraFields || []).some(path => path === field[4] || path === `${section.key}.0.${key}`);
      const recordPath = section.single || ["basic", "job_intent"].includes(section.key)
        ? field[4]
        : field[4].replace(`${section.key}.0.`, `${section.key}.${recordIndex}.`);
      const recordAdded = (parsed._recordFields || []).includes(recordPath);
      const hasValue = scope === "module"
        ? records.some(row => String(row?.[key] || "").trim())
        : String(records[recordIndex]?.[key] || "").trim();
      return !(scope === "module" ? moduleAdded || hasValue : moduleAdded || recordAdded || hasValue);
    });
    let selectedPath = "";
    const menu = el("div", "apply-field-picker-menu");
    const toggle = el("button", "apply-field-picker-toggle", known.length ? "选择预设字段" : "没有可添加的预设字段");
    toggle.type = "button";
    toggle.disabled = !known.length;
    toggle.setAttribute("aria-expanded", "false");
    toggle.setAttribute("aria-label", `${section.title}可添加字段`);
    toggle.append(el("span", "apply-field-picker-chevron"));
    const optionsList = el("div", "apply-field-picker-options");
    optionsList.hidden = true;
    known.forEach(field => {
      const option = el("button", "apply-field-picker-option", field[1]);
      option.type = "button";
      option.addEventListener("click", () => {
        selectedPath = field[4];
        toggle.firstChild.textContent = field[1];
        optionsList.hidden = true;
        toggle.setAttribute("aria-expanded", "false");
      });
      optionsList.append(option);
    });
    toggle.addEventListener("click", () => {
      optionsList.hidden = !optionsList.hidden;
      toggle.setAttribute("aria-expanded", String(!optionsList.hidden));
    });
    menu.append(toggle, optionsList);
    const addKnown = el("button", "apply-secondary-button", "添加所选字段");
    addKnown.type = "button";
    addKnown.disabled = !known.length;
    addKnown.addEventListener("click", () => {
      const field = known.find(item => item[4] === selectedPath);
      if (!field) return;
      const key = field[4].split(".").at(-1);
      if (scope === "module") {
        parsed._moduleFields = [...new Set([...(parsed._moduleFields || []), `${section.key}.${key}`])];
        parsed._hiddenFields = (parsed._hiddenFields || []).filter(path => !(path.startsWith(`${section.key}.`) && path.endsWith(`.${key}`)));
        const rowList = Array.isArray(parsed[section.key]) ? parsed[section.key] : [parsed[section.key] || {}];
        rowList.forEach((_, index) => ensurePath(parsed, field[4].includes(`${section.key}.0.`)
          ? field[4].replace(`${section.key}.0.`, `${section.key}.${index}.`)
          : field[4]));
      } else {
        const recordPath = section.single || ["basic", "job_intent"].includes(section.key)
          ? field[4]
          : field[4].replace(`${section.key}.0.`, `${section.key}.${recordIndex}.`);
        parsed._recordFields = [...new Set([...(parsed._recordFields || []), recordPath])];
        parsed._hiddenFields = (parsed._hiddenFields || []).filter(path => path !== recordPath);
        ensurePath(parsed, recordPath);
      }
      profile = parsed;
      renderParsed(parsed);
      renderExtra({}, parsed);
      scheduleProfileSave();
    });
    const custom = el("button", "apply-secondary-button", "添加自定义字段");
    custom.type = "button";
    custom.addEventListener("click", () => {
      if (picker.querySelector(".apply-custom-field-editor")) return;
      const editor = el("div", "apply-custom-field-editor");
      const labelInput = document.createElement("input");
      labelInput.type = "text";
      labelInput.maxLength = 100;
      labelInput.placeholder = "字段名称";
      labelInput.setAttribute("aria-label", "自定义字段名称");
      const inputWrap = el("div", "apply-custom-field-input-wrap");
      const cancelCustom = el("button", "apply-custom-field-cancel", "×");
      cancelCustom.type = "button";
      cancelCustom.setAttribute("aria-label", "取消添加自定义字段");
      cancelCustom.addEventListener("click", () => editor.remove());
      const confirmCustom = el("button", "apply-secondary-button", "确认");
      confirmCustom.type = "button";
      confirmCustom.addEventListener("click", () => {
        const normalizedLabel = normalizeProfileText(labelInput.value).trim().slice(0, 100);
        if (!normalizedLabel) {
          labelInput.focus();
          return;
        }
        parsed.application_extra ||= {};
        parsed.application_extra.custom_fields ||= {};
        const id = `field_${slugFieldKey(normalizedLabel)}_${Date.now().toString(36)}`;
        parsed.application_extra.custom_fields[id] = {
          key: id, label: normalizedLabel, meaning: normalizedLabel, value: "", values: {}, module: section.key, scope,
          ...(scope === "record" ? { record_index: recordIndex } : {}),
        };
        profile = parsed;
        renderParsed(parsed);
        renderExtra({}, parsed);
        scheduleProfileSave();
      });
      labelInput.addEventListener("keydown", event => {
        if (event.key === "Enter") confirmCustom.click();
        if (event.key === "Escape") editor.remove();
      });
      inputWrap.append(labelInput, cancelCustom);
      editor.append(inputWrap, confirmCustom);
      custom.insertAdjacentElement("afterend", editor);
      labelInput.focus();
    });
    const closePicker = el("button", "apply-secondary-button", "关闭");
    closePicker.type = "button";
    closePicker.addEventListener("click", () => picker.remove());
    picker.append(menu, addKnown, custom, closePicker);
    wrapper.append(picker);
  }

  function slugFieldKey(label) {
    const ascii = String(label).normalize("NFKD").toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "");
    const codepoints = [...String(label)].map(char => char.codePointAt(0).toString(16)).join("_").slice(0, 48);
    return (ascii || `field_${codepoints || "custom"}`).slice(0, 64);
  }

  function ensurePath(target, path) {
    const parts = path.split(".");
    let node = target;
    for (let index = 0; index < parts.length - 1; index += 1) {
      const part = parts[index];
      const key = /^\d+$/.test(part) ? Number(part) : part;
      const next = parts[index + 1];
      if (node[key] === undefined || node[key] === null) node[key] = /^\d+$/.test(next) ? [] : {};
      node = node[key];
    }
  }

  function renderCustomFields(parsed, section, recordIndex, grid) {
    const custom = parsed.application_extra?.custom_fields || {};
    const entries = Object.entries(custom).filter(([, item]) => (!item?.module || item.module === section.key || (section.key === "basic" && item.module === "other"))
      && (item?.scope !== "record" || Number(item.record_index) === recordIndex));
    entries.forEach(([id, item]) => {
      const labelWrap = el("div", "apply-field apply-custom-field");
      const labelRow = el("div", "apply-field-label-row");
      labelRow.append(el("span", "apply-field-label", item?.label || "自定义字段"));
      labelRow.append(removeFieldButton(item?.label || "自定义字段", () => {
        delete custom[id];
        profile = parsed;
        renderParsed(parsed);
        renderExtra({}, parsed);
        scheduleProfileSave();
      }));
      labelWrap.append(labelRow);
      const value = document.createElement("input");
      value.id = fieldInputId();
      item.values ||= {};
      if (item.values[String(recordIndex)] === undefined && recordIndex === 0 && item.value) item.values[String(recordIndex)] = item.value;
      value.value = normalizeProfileText(item.scope === "record" ? item.value || "" : item.values[String(recordIndex)] || "");
      value.placeholder = "选填";
      value.setAttribute("aria-label", item?.label || "自定义字段内容");
      value.addEventListener("input", () => {
        const cleaned = normalizeProfileText(value.value);
        if (item.scope === "record") item.value = cleaned;
        else item.values[String(recordIndex)] = cleaned;
        scheduleProfileSave();
      });
      labelWrap.append(value);
      grid.append(labelWrap);
    });
  }

  function setPath(target, path, value) {
    const parts = path.split(".");
    let node = target;
    for (const part of parts.slice(0, -1)) node = node[Number.isInteger(Number(part)) ? Number(part) : part];
    node[parts.at(-1)] = value;
  }

  const recordIdentityFields = {
    education: ["school", "major", "start_date", "end_date"],
    experience: ["company", "role", "start_date", "end_date"],
    internships: ["company", "role", "start_date", "end_date"],
    projects: ["name", "start_date", "end_date"],
    campus_experience: ["role", "start_date", "end_date"],
    awards: ["name", "date"], language_skills: ["language", "certificate"],
    computer_skills: ["skill_type"], certificates: ["name", "number"],
    family_members: ["name", "relation"], publications: ["title", "journal", "date"],
    patents: ["name", "number"], portfolio: ["name", "link"], competitions: ["name", "time"], skills: ["category"],
  };
  const hasProfileValue = value => Array.isArray(value) ? value.length > 0
    : value && typeof value === "object" ? Object.values(value).some(hasProfileValue)
      : value !== null && value !== undefined && String(value).trim() !== "";
  const normalizedIdentityValue = value => String(value || "").normalize("NFKC").replace(/\s+/g, " ").trim().toLocaleLowerCase();

  function matchingRecordIndex(section, incoming, records, used) {
    const identity = recordIdentityFields[section] || [];
    const incomingIdentity = identity.filter(key => normalizedIdentityValue(incoming?.[key]));
    if (incomingIdentity.length < 2) {
      if (incomingIdentity.length === 1) {
        const matches = records.map((row, index) => ({ row, index })).filter(({ row, index }) => !used.has(index)
          && normalizedIdentityValue(row?.[incomingIdentity[0]]) === normalizedIdentityValue(incoming[incomingIdentity[0]]));
        if (matches.length === 1) return matches[0].index;
      }
      const serialized = JSON.stringify(incoming);
      return records.findIndex((row, index) => !used.has(index) && JSON.stringify(row) === serialized);
    }
    const matches = records.map((row, index) => ({ row, index })).filter(({ row, index }) => !used.has(index)
      && incomingIdentity.filter(key => normalizedIdentityValue(row?.[key])
        && normalizedIdentityValue(row[key]) === normalizedIdentityValue(incoming[key])).length >= 2);
    return matches.length === 1 ? matches[0].index : -1;
  }

  function mergeRecognizedProfile(existing, recognized) {
    const merged = existing ? structuredClone(existing) : {};
    const changes = [];
    let preserved = 0;
    const recordSections = new Set(Object.keys(recordIdentityFields));
    const fieldChanges = (section, index, before, after, isNewRecord = false) => {
      for (const [key, value] of Object.entries(after || {})) {
        const path = `${section}.${index}.${key}`;
        if (!hasProfileValue(value)) {
          if (hasProfileValue(before?.[key])) preserved += 1;
          continue;
        }
        if (JSON.stringify(before?.[key] ?? "") === JSON.stringify(value)) continue;
        changes.push({ action: isNewRecord || !hasProfileValue(before?.[key]) ? "新增" : "更新", path, before: before?.[key] || "", after: value });
      }
      for (const [key, value] of Object.entries(before || {})) {
        if (!(key in (after || {})) && hasProfileValue(value)) preserved += 1;
      }
    };

    for (const [section, incoming] of Object.entries(recognized || {})) {
      if (section.startsWith("_")) continue;
      if (["source_id", "source_name", "source_updated_at"].includes(section)) {
        merged[section] = incoming;
        continue;
      }
      if (recordSections.has(section) && Array.isArray(incoming)) {
        const records = Array.isArray(merged[section]) ? merged[section] : [];
        const used = new Set();
        for (const row of incoming) {
          if (!row || typeof row !== "object" || !hasProfileValue(row)) continue;
          const matched = matchingRecordIndex(section, row, records, used);
          if (matched < 0) {
            const index = records.length;
            records.push(structuredClone(row));
            used.add(index);
            fieldChanges(section, index, {}, row, true);
            continue;
          }
          used.add(matched);
          const previous = records[matched];
          fieldChanges(section, matched, previous, row);
          for (const [key, value] of Object.entries(row)) if (hasProfileValue(value)) previous[key] = structuredClone(value);
        }
        for (let index = 0; index < records.length; index += 1) {
          if (!used.has(index)) preserved += Object.values(records[index] || {}).filter(hasProfileValue).length;
        }
        merged[section] = records;
        continue;
      }
      if (incoming && typeof incoming === "object" && !Array.isArray(incoming)) {
        const previous = merged[section] && typeof merged[section] === "object" ? merged[section] : {};
        const next = { ...previous };
        for (const [key, value] of Object.entries(incoming)) {
          if (!hasProfileValue(value)) {
            if (hasProfileValue(previous[key])) preserved += 1;
            continue;
          }
          if (JSON.stringify(previous[key] ?? "") !== JSON.stringify(value)) {
            changes.push({ action: hasProfileValue(previous[key]) ? "更新" : "新增", path: `${section}.${key}`, before: previous[key] || "", after: value });
            next[key] = structuredClone(value);
          }
        }
        for (const [key, value] of Object.entries(previous)) if (!(key in incoming) && hasProfileValue(value)) preserved += 1;
        merged[section] = next;
        continue;
      }
      if (!hasProfileValue(incoming)) {
        if (hasProfileValue(merged[section])) preserved += 1;
        continue;
      }
      if (JSON.stringify(merged[section] ?? "") !== JSON.stringify(incoming)) {
        changes.push({ action: hasProfileValue(merged[section]) ? "更新" : "新增", path: section, before: merged[section] || "", after: incoming });
        merged[section] = structuredClone(incoming);
      }
    }
    return { profile: merged, changes, preserved };
  }

  function renderRecognitionChanges(result) {
    let panel = document.querySelector("#applyRecognitionChanges");
    if (!panel) {
      panel = document.createElement("section");
      panel.id = "applyRecognitionChanges";
      panel.className = "apply-recognition-changes";
      panel.setAttribute("aria-live", "polite");
      profileColumns.before(panel);
    }
    if (!result) { panel.hidden = true; panel.replaceChildren(); return; }
    panel.hidden = false;
    const added = result.changes.filter(change => change.action === "新增").length;
    const updated = result.changes.length - added;
    const heading = document.createElement("strong");
    heading.textContent = `本次识别：新增 ${added} 项，更新 ${updated} 项，保留 ${result.preserved} 项未识别内容`;
    const details = document.createElement("p");
    details.textContent = `小狸先把识别到的变化收好啦，点下面展开检查；确认并保存后才会应用。原有未识别内容会保留，删除请到资料模块手动操作。${result.recoveredFields?.length ? `有 ${result.recoveredFields.length} 个长文本按原文记录补全了，记得核对哦。` : ""}${result.unverifiedFields?.length ? `有 ${result.unverifiedFields.length} 个出处暂时对不上的字段先跳过啦。` : ""}`;
    panel.replaceChildren(heading, details);
    const buildChangeRow = change => {
      const parts = change.path.split(".");
      const section = moduleTitles[parts[0]] || parts[0];
      const fieldKey = parts.at(-1);
      const field = groups.flatMap(group => group.fields || []).find(item => item[4]?.startsWith(`${parts[0]}.`) && item[4].endsWith(`.${fieldKey}`));
      const label = `${section}${/^\d+$/.test(parts[1] || "") ? ` ${Number(parts[1]) + 1}` : ""} · ${field?.[1] || fieldKey}`;
      const stringify = value => Array.isArray(value) ? value.join("、") : String(value || "").replace(/\s+/g, " ").slice(0, 90);
      const item = document.createElement("li");
      item.textContent = `${change.action} ${label}${change.action === "更新" ? `：${stringify(change.before)} → ` : "："}${stringify(change.after)}`;
      return item;
    };
    if (result.changes.length) {
      const allChanges = document.createElement("details");
      allChanges.className = "apply-recognition-change-list";
      const summary = document.createElement("summary");
      summary.textContent = `🦊 展开看看这 ${result.changes.length} 项变化`;
      const allRows = document.createElement("ul");
      result.changes.forEach(change => allRows.append(buildChangeRow(change)));
      allChanges.append(summary, allRows);
      panel.append(allChanges);
    }
  }

  function syncVisibleProfileEdits() {
    if (!profile) return;
    leftHost.querySelectorAll("[data-profile-path]").forEach(input => {
      const path = input.dataset.profilePath;
      const value = normalizeProfileText(input.value);
      setPath(profile, path, /\.(?:bullets|links)$/.test(path) ? value.split(/\n|、/).map(part => part.trim()).filter(Boolean) : value);
    });
    const ageInput = leftHost.querySelector("[data-derived-age]");
    if (ageInput) profile.basic.age = ageInput.value;
    profile.application_extra = currentExtra();
    persistProfileCache();
  }

  function setResumeStatus(text, state = "pending") {
    status.textContent = text;
    status.dataset.state = state;
  }

  function scheduleProfileSave() {
    setResumeStatus("正在暂存到本机…", "pending");
    const targetSourceId = sourceId;
    let snapshot;
    try { snapshot = structuredClone(profile); } catch (_) { snapshot = profile; }
    clearTimeout(profileSaveTimer);
    profileSaveTimer = setTimeout(() => {
      const saved = persistProfileCacheFor(snapshot, targetSourceId);
      setResumeStatus(saved ? "修改已暂存在本机" : "本机暂存失败，请检查浏览器存储", saved ? "ready" : "error");
    }, 200);
  }

  async function loadOneClickApplyProfile(recognize = false) {
    try {
      emptyRecognitionPending = false;
      emptyRecognitionHadExisting = false;
      const docs = JSON.parse(localStorage.getItem(docsKey) || "{}");
      if (!recognize) renderRecognitionChanges(null);
      const selectedId = populateResumeSelect(docs);
      const previousSourceId = sourceId;
      const selectedDoc = (docs.items || []).find(item => item.id === selectedId);
      const markdown = String(selectedDoc?.markdown || "").trim();
      const invalidResume = !markdown || markdown === "# 姓名\n手机 | 邮箱\n## 教育背景\n## 实习经历"
        || (markdown.includes("zhangming@example.com") && markdown.includes("华中科技大学"));
      const doc = selectedDoc && !invalidResume ? selectedDoc : null;
      const recognizeButton = document.querySelector("#applyReloadResume");
      recognizeButton.disabled = !doc || recognize;

      if (!doc) {
        source.textContent = "未选择简历";
        profile = null;
        confirmButton.disabled = true;
        renderParsed({ basic: {}, education: [], experience: [], projects: [], skills: [] });
        renderExtra({}, {});
        setWorkspaceMode(false);
        setResumeStatus("选择简历开始", "empty");
        return;
      }

      if (previousSourceId !== doc.id) {
        profile = null;
        confirmButton.disabled = true;
        renderParsed({ basic: {}, education: [], experience: [], projects: [], skills: [] });
        renderExtra({}, {});
        setWorkspaceMode(false);
      }
      sourceId = doc.id;
      source.textContent = doc.name || "当前简历";
      recognizeButton.textContent = recognize ? "识别中…" : "识别简历";

      let saved = null;
      let savedRequestSucceeded = false;
      try {
        const savedResponse = await fetch("/api/resume/profile/active", { cache: "no-store" });
        const savedResult = await savedResponse.json();
        saved = savedResult.profile;
        savedRequestSucceeded = savedResponse.ok && savedResult.ok;
      } catch (_) { }
      const sameResumeRevision = saved?.profile?.source_updated_at === String(doc.updatedAt || "");
      const savedMatchesDocument = saved?.source_resume_id === doc.id && saved.confirmed && sameResumeRevision;
      profileSavedAt = savedMatchesDocument ? String(saved.updated_at || "") : "";
      const cachedEntry = readProfileCacheEntry(doc);
      const cachedProfile = cachedEntry && (!savedRequestSucceeded || cachedEntry.saved_at === profileSavedAt)
        ? cachedEntry.profile : null;

      if (recognize) {
        confirmButton.disabled = true;
        setResumeStatus("正在解析简历…", "pending");
        try {
          const response = await fetch("/api/resume/profile/parse", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ source_id: doc.id, source_name: doc.name, source_updated_at: doc.updatedAt, resume_text: doc.markdown }),
          });
          const result = await response.json();
          if (!response.ok || !result.ok) throw new Error(result.error || "简历解析失败");
          const existingProfile = cachedProfile || (savedMatchesDocument ? saved.profile : null);
          const recognizedHasContent = profileHasUserContent(result.profile);
          emptyRecognitionPending = !recognizedHasContent;
          emptyRecognitionHadExisting = profileHasUserContent(existingProfile);
          const mergeResult = mergeRecognizedProfile(existingProfile, result.profile);
          mergeResult.unverifiedFields = result.profile._unverified_fields || [];
          mergeResult.recoveredFields = result.profile._recovered_fields || [];
          profile = mergeResult.profile;
          profile.application_extra = {
            ...(result.profile.application_extra || {}),
            ...(profile.application_extra || {}),
            ...loadExtra(),
          };
          const cached = persistProfileCache();
          const parsedFieldCount = renderParsed(profile);
          renderRecognitionChanges(mergeResult);
          const extra = loadExtra();
          renderExtra(extra, profile);
          setWorkspaceMode(true);
          confirmButton.disabled = emptyRecognitionPending && !profileHasUserContent(profile);
          confirmButton.textContent = emptyRecognitionPending
            ? (emptyRecognitionHadExisting ? "确认并保存已有资料" : "确认并保存手动补充资料")
            : "确认并保存本次变更";
          const recognitionStatus = emptyRecognitionPending
            ? (emptyRecognitionHadExisting ? "本次未识别到新字段；已有资料未变，可确认保存或重新识别" : "本次未识别到字段；请重试识别或手动补充资料")
            : mergeResult.unverifiedFields.length ? `有 ${mergeResult.unverifiedFields.length} 个字段无法核验，已跳过；其余变更待确认`
              : mergeResult.recoveredFields.length ? "有长文本按原文记录填充；请检查后确认"
                : parsedFieldCount ? "识别变更待确认：检查内容后点击确认并保存" : "识别完成";
          setResumeStatus(cached ? recognitionStatus : "识别完成，但本机暂存失败", cached ? (emptyRecognitionPending ? "pending" : "ready") : "error");
        } finally {
          recognizeButton.disabled = false;
          recognizeButton.textContent = "重新识别";
        }
        return;
      }

      if (cachedProfile) {
        profile = cachedProfile;
        const count = renderParsed(profile);
        const extra = loadExtra();
        renderExtra(extra, profile);
        setWorkspaceMode(true);
        confirmButton.disabled = false;
        recognizeButton.textContent = "重新识别";
        setResumeStatus(count ? "已加载本机暂存资料" : "已加载暂存资料，未识别到简历字段", "ready");
        return;
      }

      if (savedMatchesDocument) {
        profile = saved.profile;
        persistProfileCache();
        const count = renderParsed(profile);
        const extra = loadExtra();
        renderExtra(Object.keys(extra).length ? extra : (profile.application_extra || {}), profile);
        setWorkspaceMode(true);
        confirmButton.disabled = false;
        recognizeButton.textContent = "重新识别";
        setResumeStatus("已加载已确认资料", "ready");
      } else {
        profile = null;
        confirmButton.disabled = true;
        renderParsed({ basic: {}, education: [], experience: [], projects: [], skills: [] });
        renderExtra({}, {});
        setWorkspaceMode(false);
        setResumeStatus("点击「识别简历」开始", "pending");
      }
    } catch (error) {
      setWorkspaceMode(Boolean(profile));
      confirmButton.disabled = !profile;
      setResumeStatus(error.message || "简历解析失败，请检查模型配置后重试", "error");
    } finally {
      const recognizeButton = document.querySelector("#applyReloadResume");
      if (recognizeButton.textContent === "识别中…") {
        recognizeButton.disabled = false;
        recognizeButton.textContent = "重新识别";
      } else {
        recognizeButton.disabled = !resumeSelect.value;
      }
    }
  }

  async function uploadResume() {
    document.querySelector("#resumeStudioTab")?.click();
    document.querySelector("#studioUploadResumeButton")?.click();
  }

  document.querySelector("#applyUploadResume").addEventListener("click", uploadResume);
  document.querySelector("#applyReloadResume").addEventListener("click", () => loadOneClickApplyProfile(true));
  resumeSelect.addEventListener("change", () => {
    try { localStorage.setItem("jat.oneClickApply.selectedResumeId", resumeSelect.value); } catch (_) { }
    loadOneClickApplyProfile();
  });
  confirmButton.addEventListener("click", async () => {
    if (!profile) return;
    const missingCustom = Object.entries(profile.application_extra?.custom_fields || {}).find(([, field]) => !String(field?.label || "").trim());
    if (missingCustom) {
      profile._activeModule = missingCustom[1].module || "basic";
      renderParsed(profile);
      renderExtra({}, profile);
      leftHost.querySelector(`[data-custom-label="${missingCustom[0]}"]`)?.focus();
      setResumeStatus("请先填写自定义字段名称，再确认保存", "pending");
      return;
    }
    confirmButton.disabled = true;
    confirmButton.textContent = "正在保存…";
    syncVisibleProfileEdits();
    const updated = structuredClone(profile);
    try {
      const response = await fetch("/api/resume/profile/confirm", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ source_id: sourceId, profile: updated }),
      });
      const result = await response.json();
      if (!response.ok || !result.ok) throw new Error(result.error || "资料保存失败");
      profile = updated;
      emptyRecognitionPending = false;
      emptyRecognitionHadExisting = false;
      profileSavedAt = String(result.profile?.updated_at || profileSavedAt);
      persistProfileCache();
      localStorage.setItem(extraStorageKey(), JSON.stringify(updated.application_extra));
      renderRecognitionChanges(null);
      setResumeStatus("资料已确认并保存，可供浏览器扩展读取", "ready");
    } catch (error) {
      setResumeStatus(error.message || "资料保存失败", "error");
    } finally {
      confirmButton.disabled = !profile;
        confirmButton.textContent = "确认并保存";
    }
  });

  window.loadOneClickApplyProfile = loadOneClickApplyProfile;
  renderExtra();
})();
