def html_page() -> str:
    return """<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>校招进度</title>
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/@picocss/pico@2/css/pico.min.css">
  <style>
    :root {
      color-scheme: light;
      --pico-font-family: Arial, "Microsoft YaHei", sans-serif;
      --pico-primary: #155e75;
      --pico-primary-hover: #164e63;
      --pico-primary-focus: rgba(21, 94, 117, 0.18);
      --pico-border-radius: 0.5rem;
      --page-bg: #f6f8fb;
      --panel-bg: #ffffff;
      --panel-border: #dde5ee;
      --muted-text: #5b6975;
      --soft-bg: #f2f6f9;
      --row-hover: #f8fbfc;
      --success-bg: #e7f6ee;
      --success-text: #116a3d;
      --warning-bg: #fff7e6;
      --warning-text: #8a5a00;
      --danger-bg: #fdecec;
      --danger-text: #9f1d1d;
    }
    * { box-sizing: border-box; }
    html {
      min-height: 100%;
      background: var(--page-bg);
    }
    body {
      margin: 0;
      min-height: 100vh;
      background: var(--page-bg);
      color: #182026;
    }
    .app-shell {
      width: min(1180px, calc(100% - 40px));
      margin: 0 auto;
      padding: 28px 0 36px;
    }
    .app-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
      margin-bottom: 18px;
    }
    .title-block {
      min-width: 0;
    }
    .eyebrow {
      margin: 0 0 4px;
      color: var(--muted-text);
      font-size: 13px;
    }
    h1 {
      margin: 0;
      font-size: 24px;
      font-weight: 700;
    }
    #syncButton {
      width: auto;
      min-width: 144px;
      margin: 0;
      font-size: 14px;
    }
    #syncButton[hidden] {
      display: none;
    }
    .status-bar {
      position: fixed;
      left: 50%;
      top: 20px;
      z-index: 20;
      display: inline-flex;
      align-items: flex-start;
      justify-content: center;
      gap: 12px;
      width: fit-content;
      max-width: min(520px, calc(100vw - 32px));
      min-height: 38px;
      margin: 0;
      padding: 9px 14px;
      border: 1px solid var(--panel-border);
      border-radius: var(--pico-border-radius);
      background: var(--panel-bg);
      box-shadow: 0 10px 24px rgba(24, 32, 38, 0.12);
      opacity: 0;
      pointer-events: none;
      transform: translate(-50%, -8px);
      transition: opacity 0.18s ease, transform 0.18s ease;
    }
    .status-bar.is-visible {
      opacity: 1;
      pointer-events: auto;
      transform: translate(-50%, 0);
    }
    #status {
      margin: 0;
      color: #24313a;
      font-size: 14px;
      line-height: 1.4;
      max-width: min(560px, calc(100vw - 100px));
      text-align: left;
      white-space: pre-line;
    }
    .status-pill {
      display: none;
    }
    .dashboard-panel {
      margin: 0;
      padding: 0;
      overflow: hidden;
      border: 1px solid var(--panel-border);
      border-radius: var(--pico-border-radius);
      background: var(--panel-bg);
      box-shadow: none;
    }
    .view-tabs {
      display: inline-flex;
      align-items: flex-end;
      gap: 0;
      max-width: 100%;
      margin: 0 0 -1px 12px;
      padding: 0;
      overflow-x: auto;
      position: relative;
      z-index: 2;
    }
    .view-tab {
      width: auto;
      margin: 0;
      min-height: 38px;
      padding: 0 16px;
      border: 1px solid var(--panel-border);
      border-radius: 8px 8px 0 0;
      background: #edf3f7;
      color: #40535f;
      font-size: 14px;
      box-shadow: none;
    }
    .view-tab + .view-tab {
      margin-left: -1px;
    }
    .view-tab[aria-selected="true"] {
      border-bottom-color: var(--panel-bg);
      background: var(--panel-bg);
      color: #155e75;
      font-weight: 700;
    }
    .tab-panel[hidden] {
      display: none;
    }
    .panel-header {
      display: flex;
      align-items: flex-start;
      justify-content: space-between;
      gap: 14px;
      padding: 16px 18px;
      border-bottom: 1px solid var(--panel-border);
      background: #fbfcfd;
    }
    .panel-header h2 {
      margin: 0 0 4px;
      font-size: 18px;
      line-height: 1.35;
    }
    .panel-header p {
      margin: 0;
      color: var(--muted-text);
      font-size: 13px;
    }
    .capture-preview-body { display: grid; gap: 12px; padding: 16px 18px 18px; }
    .capture-preview-list { display: grid; gap: 10px; }
    .capture-preview-item { margin: 0; padding: 12px; border: 1px solid var(--panel-border); border-radius: var(--pico-border-radius); background: #fff; }
    .capture-preview-item h3 { margin: 0 0 6px; font-size: 14px; }
    .capture-preview-item p { margin: 4px 0; color: var(--muted-text); font-size: 13px; overflow-wrap: anywhere; }
    .capture-preview-item pre { margin: 8px 0 0; padding: 10px; background: var(--soft-bg); font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere; }
    #refreshCapturePreviewButton { width: fit-content; margin: 0; }
    .opportunity-body {
      display: grid;
      gap: 16px;
      padding: 16px 18px 18px;
    }
    .opportunity-toolbar {
      display: flex;
      flex-wrap: wrap;
      gap: 12px;
      align-items: center;
    }
    #opportunitySearch {
      flex: 1 1 280px;
      margin: 0;
      min-height: 38px;
      font-size: 14px;
    }
    #opportunityIndustry { flex: 0 1 240px; min-width:180px; max-width:100%; margin:0; }
    .industry-tabs {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
    }
    .filter-row {
      display: grid;
      gap: 8px;
    }
    .filter-label {
      margin: 0;
      color: var(--muted-text);
      font-size: 13px;
      font-weight: 700;
    }
    .industry-chip {
      width: auto;
      min-height: 32px;
      margin: 0;
      padding: 0 11px;
      border: 1px solid #d5e0e8;
      border-radius: 999px;
      background: #fff;
      color: #40535f;
      font-size: 13px;
      box-shadow: none;
    }
    .industry-chip[aria-pressed="true"] {
      border-color: #9cc7d4;
      background: #e7f1f4;
      color: #155e75;
    }
    .opportunity-summary {
      color: var(--muted-text);
      font-size: 13px;
    }
    .opportunity-list {
      display: grid;
      gap: 10px;
    }
    .job-catalog-header { align-items:center; flex-wrap:wrap; }
    .job-catalog-header > div { display:grid; gap:5px; min-width:min(100%, 360px); flex:1 1 480px; }
    #syncJobCatalogButton { flex:0 0 auto; white-space:nowrap; }
    .job-catalog-stats { padding:14px 18px 0; }
    .job-catalog-table-wrap { max-width:100%; overflow:auto; overscroll-behavior-x:contain; border:1px solid var(--panel-border); border-radius:8px; }
    .job-catalog-table { width:100%; min-width:820px; table-layout:auto; border-collapse:collapse; background:#fff; }
    .job-catalog-table th,.job-catalog-table td { padding:11px 10px; border-bottom:1px solid #e7edf2; text-align:left; vertical-align:middle; }
    .job-catalog-table th { background:#f8fafc; color:#637487; font-size:13px; white-space:nowrap; }
    .job-catalog-table td { font-size:14px; white-space:nowrap; }
    .job-catalog-table .company-name,.job-catalog-table .job-cell-text { display:block; max-width:clamp(150px,20vw,300px); overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
    .job-catalog-table .job-tag { max-width:100%; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
    .job-catalog-table .job-mark-actions { display:flex; flex-wrap:wrap; align-items:center; gap:4px; }
    .job-catalog-table button { width:auto; min-height:30px; margin:0; padding:3px 8px; font-size:12px; }
    .job-catalog-table .is-active { background:#e7f6ee; color:#116a3d; }
    .job-tag { display:inline-block; margin-top:5px; padding:3px 8px; background:#f2f5f8; border-radius:12px; color:#637487; font-size:12px; }
    .job-deadline { white-space:nowrap; }
    .opportunity-pagination {
      display: flex;
      align-items: center;
      justify-content: flex-end;
      gap: 8px;
      min-height: 34px;
    }
    .table-pagination {
      display: flex;
      align-items: center;
      justify-content: flex-end;
      gap: 12px;
      min-height: 44px;
      padding: 6px 12px;
      border-top: 1px solid #edf1f5;
      background: #fbfcfd;
    }
    .opportunity-pagination[hidden],
    .table-pagination[hidden] {
      display: none;
    }
    .opportunity-pagination button {
      width: 32px;
      min-width: 32px;
      height: 32px;
      min-height: 32px;
      margin: 0;
      padding: 0;
      border: 1px solid #d5e0e8;
      border-radius: 6px;
      background: #fff;
      color: #40535f;
      box-shadow: none;
      font-size: 17px;
      line-height: 1;
    }
    .table-page-controls > button {
      width: 26px;
      min-width: 26px;
      height: 26px;
      min-height: 26px;
      margin: 0;
      padding: 0;
      border: 1px solid #d5e0e8;
      border-radius: 6px;
      background: #fff;
      color: #40535f;
      box-shadow: none;
      font-size: 17px;
      line-height: 1;
    }
    .opportunity-pagination button:hover:not(:disabled),
    .table-page-controls > button:hover:not(:disabled),
    .table-page-number:hover:not([aria-current="page"]) {
      border-color: #9cc7d4;
      background: #f3fafc;
      color: #155e75;
    }
    .opportunity-pagination button:disabled,
    .table-page-controls > button:disabled {
      background: #f6f8fa;
      color: #b0bcc5;
      cursor: not-allowed;
    }
    .opportunity-page-status {
      min-width: 64px;
      color: var(--muted-text);
      font-size: 13px;
      line-height: 1.4;
    }
    .table-page-controls {
      display: inline-flex;
      align-items: center;
      gap: 4px;
    }
    .table-page-numbers {
      display: inline-flex;
      align-items: center;
      gap: 3px;
    }
    .table-page-controls .table-page-number {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      flex: 0 0 28px;
      width: 28px;
      min-width: 28px;
      height: 28px;
      min-height: 28px;
      margin: 0;
      padding: 0;
      border: 1px solid #d5e0e8;
      border-radius: 7px;
      background: #fff;
      color: #40535f;
      font-size: 12px;
      font-weight: 600;
      line-height: 1;
    }
    .table-page-controls .table-page-number[aria-current="page"] {
      border-color: #155e75;
      background: #155e75;
      color: #fff;
      box-shadow: 0 2px 5px rgba(21, 94, 117, 0.16);
    }
    .table-page-ellipsis {
      min-width: 20px;
      color: #91a0aa;
      text-align: center;
    }
    .resume-body {
      display: grid;
      grid-template-columns: 300px minmax(0, 1fr);
      gap: 16px;
      padding: 16px 18px 18px;
    }
    .resume-sidebar,
    .resume-main {
      min-width: 0;
    }
    .resume-actions {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      align-items: center;
      margin-bottom: 12px;
    }
    .resume-actions button,
    .resume-input-actions button,
    .resume-toolbar button {
      width: auto;
      min-height: 34px;
      margin: 0;
      padding: 0 12px;
      font-size: 13px;
    }
    .category-list,
    .advice-sections {
      display: grid;
      gap: 10px;
    }
    .category-item,
    .advice-item,
    .parsed-block {
      border: 1px solid #e1e8ef;
      border-radius: var(--pico-border-radius);
      background: #fff;
      padding: 12px;
    }
    .category-item {
      cursor: pointer;
    }
    .category-item[aria-selected="true"] {
      border-color: #9cc7d4;
      background: #f3fafc;
    }
    .category-item h3,
    .advice-item h3,
    .parsed-block h3 {
      margin: 0 0 6px;
      font-size: 14px;
      line-height: 1.4;
    }
    .category-item p,
    .advice-item p,
    .parsed-block p {
      margin: 0;
      color: var(--muted-text);
      font-size: 13px;
      line-height: 1.55;
    }
    .jd-mini-list {
      margin: 8px 0 0;
      padding-left: 18px;
      color: #40535f;
      font-size: 13px;
      line-height: 1.45;
    }
    .resume-toolbar {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      align-items: center;
    }
    .resume-file-panel {
      display: grid;
      gap: 10px;
      padding: 14px;
      margin-bottom: 14px;
      border: 1px solid #e1e8ef;
      border-radius: var(--pico-border-radius);
      background: #fff;
    }
    .resume-file-name {
      margin: 0;
      color: var(--muted-text);
      font-size: 13px;
    }
    #resumeFile {
      display: none;
    }
    #deleteResumeButton {
      border-color: #e6b7b7;
      background: var(--danger-bg);
      color: var(--danger-text);
    }
    #deleteResumeButton:hover {
      border-color: #d78f8f;
      background: #f9dada;
    }
    .decision-pill {
      display: inline-flex;
      width: fit-content;
      border-radius: 999px;
      padding: 4px 9px;
      margin-bottom: 8px;
      font-size: 13px;
      font-weight: 700;
    }
    .decision-pill.recommend {
      background: var(--success-bg);
      color: var(--success-text);
    }
    .decision-pill.revise {
      background: var(--warning-bg);
      color: var(--warning-text);
    }
    .advice-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 10px;
    }
    .annotation-workspace {
      display: grid;
      grid-template-columns: minmax(0, 1fr) 340px;
      gap: 18px;
      align-items: start;
    }
    .annotation-layout {
      display: grid;
      gap: 10px;
    }
    .annotation-toolbar {
      display: flex;
      align-items: center;
      justify-content: flex-end;
      gap: 4px;
    }
    .annotation-toolbar button {
      width: auto;
      min-width: 28px;
      height: 28px;
      min-height: 28px;
      margin: 0;
      padding: 0 8px;
      border-radius: 6px;
      border-color: #d8e0e7;
      background: #fff;
      color: #3f4f5b;
      font-size: 15px;
      font-weight: 700;
      line-height: 26px;
      box-shadow: none;
    }
    .annotation-toolbar button[aria-current="page"] {
      border-color: #2f80ed;
      background: #2f80ed;
      color: #fff;
    }
    .page-ellipsis {
      min-width: 18px;
      color: var(--muted-text);
      font-size: 13px;
      text-align: center;
    }
    .comment-list {
      display: grid;
      gap: 8px;
    }
    .resume-paper {
      display: block;
      border: 1px solid #e7ebf0;
      border-radius: 8px;
      background: #fff;
      padding: 24px 32px;
      min-height: 420px;
      box-shadow: 0 10px 28px rgba(31, 41, 55, 0.06);
    }
    .resume-page-header {
      display: flex;
      align-items: center;
      margin-bottom: 18px;
      padding-bottom: 12px;
      border-bottom: 1px solid #edf1f5;
    }
    .resume-page-title {
      display: grid;
      gap: 4px;
    }
    .resume-page-title h3 {
      margin: 0;
      color: #1f2933;
      font-size: 18px;
      line-height: 1.35;
      font-weight: 700;
    }
    .page-nav {
      display: flex;
      align-items: center;
      gap: 8px;
    }
    .page-nav button {
      width: 30px;
      min-width: 30px;
      min-height: 30px;
      margin: 0;
      padding: 0;
      border-color: #d8e0e7;
      background: #fff;
      color: #3f4f5b;
      border-radius: 999px;
      font-weight: 700;
      box-shadow: none;
    }
    .page-index {
      min-width: 36px;
      color: var(--muted-text);
      font-size: 13px;
      text-align: center;
    }
    .resume-doc-section {
      position: relative;
      padding: 4px 0 10px;
    }
    .comment-card {
      border: 1px solid #e5eaf0;
      border-radius: 8px;
      background: #fff;
      padding: 12px;
    }
    .comment-list .comment-card {
      cursor: pointer;
      transition: border-color 0.16s ease, box-shadow 0.16s ease;
    }
    .comment-list .comment-card:hover {
      border-color: #b8d5df;
      box-shadow: 0 6px 18px rgba(30, 44, 52, 0.08);
    }
    .resume-doc-section.is-active {
      background: transparent;
    }
    .comment-title-row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
    }
    .resume-doc-section h3,
    .comment-card h3 {
      margin: 0;
      font-size: 14px;
      line-height: 1.4;
    }
    .resume-doc-text {
      margin: 0;
      color: #26323b;
      font-size: 14px;
      line-height: 1.78;
    }
    .resume-doc-text p,
    .resume-doc-text ul,
    .resume-doc-text ol {
      margin: 8px 0;
    }
    .resume-doc-text ul,
    .resume-doc-text ol {
      padding-left: 20px;
    }
    .resume-doc-text li {
      margin: 5px 0;
    }
    .resume-doc-text strong,
    .quote-highlight strong {
      color: #1f2933;
      font-weight: 700;
    }
    .resume-doc-text h4 {
      margin: 16px 0 8px;
      color: #1f2933;
      font-size: 15px;
      line-height: 1.45;
    }
    .comment-panel {
      position: sticky;
      top: 76px;
      border: 0;
      background: transparent;
      padding: 0;
      box-shadow: none;
    }
    .section-subtitle,
    .comment-summary,
    .comment-detail {
      margin: 6px 0 0;
      color: var(--muted-text);
      font-size: 13px;
      line-height: 1.55;
    }
    .comment-count,
    .comment-badge {
      flex: 0 0 auto;
      border-radius: 999px;
      padding: 3px 8px;
      background: var(--soft-bg);
      color: #40535f;
      font-size: 12px;
      font-weight: 700;
    }
    .comment-marker {
      position: absolute;
      top: 8px;
      right: 0;
      width: 28px;
      min-width: 28px;
      height: 28px;
      min-height: 28px;
      margin: 0;
      padding: 0;
      border-radius: 999px;
      border: 1px solid #b8d5df;
      background: #f3fafc;
      color: #155e75;
      font-size: 12px;
      font-weight: 700;
      line-height: 26px;
      box-shadow: none;
    }
    .comment-marker.is-muted {
      border-color: #d7dde3;
      background: #f2f4f6;
      color: #7a8790;
    }
    .quote-highlight {
      background: #fff4c2;
      border-bottom: 2px solid #f3c84b;
      border-radius: 2px;
      padding: 1px 2px;
    }
    .comment-index {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      width: 22px;
      min-width: 22px;
      height: 22px;
      border-radius: 999px;
      background: #2f80ed;
      color: #fff;
      font-size: 12px;
      font-weight: 700;
    }
    .comment-badge.must {
      background: var(--danger-bg);
      color: var(--danger-text);
    }
    .comment-badge.should {
      background: var(--warning-bg);
      color: var(--warning-text);
    }
    .comment-badge.optional {
      background: var(--soft-bg);
      color: #40535f;
    }
    .comment-actions {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin-top: 10px;
    }
    .comment-actions button {
      width: auto;
      min-height: 30px;
      margin: 0;
      padding: 0 10px;
      font-size: 12px;
    }
    .comment-actions button.icon-action {
      width: 30px;
      min-width: 30px;
      padding: 0;
      font-weight: 700;
    }
    .comment-card.is-done,
    .comment-card.is-ignored {
      opacity: 0.62;
    }
    .comment-meta {
      display: flex;
      align-items: center;
      gap: 8px;
      margin-bottom: 8px;
    }
    .comment-section-label {
      margin: 12px 0 4px;
      color: #6b7a86;
      font-size: 12px;
      font-weight: 700;
    }
    .comment-bullets {
      margin: 4px 0 0;
      padding-left: 18px;
      color: #33434f;
      font-size: 13px;
      line-height: 1.6;
    }
    .rewrite-block {
      margin: 6px 0 0;
      padding: 10px 12px;
      border-left: 3px solid #8bb8ff;
      border-radius: 6px;
      background: #f5f9ff;
      color: #253746;
      font-size: 13px;
      line-height: 1.65;
    }
    .opportunity-item {
      margin: 0;
      padding: 12px;
      border: 1px solid #e1e8ef;
      border-radius: var(--pico-border-radius);
      background: #fff;
    }
    .opportunity-title {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      align-items: center;
      margin-bottom: 6px;
    }
    .opportunity-company {
      color: #155e75;
      font-weight: 700;
      line-height: 1.4;
      text-decoration: none;
    }
    .opportunity-company:hover {
      text-decoration: underline;
    }
    .capture-state {
      border-radius: 999px;
      padding: 3px 8px;
      font-size: 12px;
      font-weight: 700;
      line-height: 1.4;
    }
    .opportunity-location {
      margin: 0;
      color: var(--muted-text);
      font-size: 14px;
      line-height: 1.55;
    }
    .table-count {
      flex: 0 0 auto;
      color: var(--muted-text);
      font-size: 13px;
    }
    .sync-status-header {
      position: relative;
      display: inline-flex;
      align-items: center;
    }
    th.sync-status-th {
      overflow: visible;
      z-index: 4;
    }
    .sync-status-filter-toggle {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      width: 22px;
      min-width: 22px;
      height: 22px;
      min-height: 22px;
      margin: 0 0 0 3px;
      padding: 0;
      border: 0;
      border-radius: 5px;
      background: transparent;
      color: #667784;
      font-size: 12px;
      line-height: 1;
      box-shadow: none;
      cursor: pointer;
    }
    .sync-status-filter-toggle:hover,
    .sync-status-filter-toggle[aria-expanded="true"] {
      background: #e4edf2;
      color: #155e75;
    }
    .sync-status-filter-toggle.is-filtered {
      background: #e3f1f3;
      color: #155e75;
    }
    .sync-status-menu {
      position: absolute;
      top: calc(100% + 7px);
      left: 0;
      z-index: 10;
      display: grid;
      gap: 2px;
      width: 156px;
      min-width: 156px;
      max-width: calc(100vw - 32px);
      box-sizing: border-box;
      padding: 5px;
      border: 1px solid #dce5eb;
      border-radius: 9px;
      background: #fff;
      box-shadow: 0 8px 22px rgba(24, 42, 54, 0.16);
    }
    .sync-status-menu[hidden] {
      display: none;
    }
    .sync-status-menu button {
      display: flex;
      align-items: center;
      gap: 9px;
      width: 100%;
      min-height: 34px;
      margin: 0;
      padding: 6px 9px;
      border: 0;
      border-radius: 6px;
      background: transparent;
      color: #293943;
      text-align: left;
      font-size: 13px;
      font-weight: 500;
      box-shadow: none;
    }
    .sync-status-menu button:hover {
      background: #f1f6f8;
      color: #155e75;
    }
    .sync-status-menu button[aria-checked="true"] {
      background: #eaf3f5;
      color: #155e75;
      font-weight: 700;
    }
    .sync-status-menu-check {
      width: 14px;
      color: #155e75;
      text-align: center;
      font-size: 12px;
    }
    .table-wrap {
      overflow: auto;
      background: #fff;
    }
    table {
      width: 100%;
      min-width: 820px;
      border-collapse: collapse;
      table-layout: fixed;
      margin: 0;
    }
    th, td {
      border-bottom: 1px solid #edf1f5;
      padding: 8px 10px;
      text-align: left;
      vertical-align: middle;
      font-size: 14px;
      line-height: 1.35;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
      max-width: 34ch;
    }
    th {
      position: sticky;
      top: 0;
      background: #f0f4f7;
      color: #24313a;
      font-weight: 700;
      z-index: 1;
    }
    tbody tr:hover td {
      background: var(--row-hover);
    }
    tr:last-child td { border-bottom: 0; }
    tr.is-selected td {
      background: var(--row-hover);
    }
    .jd-toggle {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      border: 0;
      background: transparent;
      color: #526573;
      appearance: none;
      border-radius: 0;
      width: 16px;
      min-width: 16px;
      height: 20px;
      min-height: 20px;
      margin: 0;
      padding: 0;
      font-weight: 700;
      font-size: 13px;
      line-height: 20px;
      box-shadow: none;
    }
    .jd-toggle:hover { background: transparent; color: #155e75; }
    .jd-toggle:focus-visible { outline: 2px solid #3b82a0; outline-offset: 2px; }
    .jd-toggle.has-match {
      color: #155e75;
    }
    .jd-toggle[aria-expanded="true"] {
      background: transparent;
      color: #155e75;
    }
    .job-cell {
      display: flex;
      align-items: center;
      gap: 6px;
      min-width: 0;
      white-space: nowrap;
    }
    .job-cell .job-title { flex: 1 1 auto; max-width: 42ch; }
    .company-input {
      display: block;
      width: 100%;
      min-width: 0;
      min-height: 0;
      margin: 0;
      border: 1px solid transparent;
      border-radius: 6px;
      background: transparent;
      color: inherit;
      padding: 5px 1px;
      font: inherit;
      line-height: 1.4;
      text-align: left;
    }
    .company-input:hover,
    .company-input:focus {
      border-color: #bfd3df;
      background: #fff;
      outline: none;
    }
    .row-actions {
      display: flex;
      align-items: center;
      justify-content: center;
      gap: 6px;
      white-space: nowrap;
    }
    .row-actions button {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      width: auto;
      min-height: 32px;
      margin: 0;
      padding: 0 10px;
      border: 1px solid #d5e0e8;
      border-radius: 6px;
      background: #fff;
      color: #155e75;
      font-size: 13px;
      line-height: 1.2;
      box-shadow: none;
    }
    .row-actions button:disabled { opacity: 0.65; cursor: wait; }
    .row-actions button:hover { background: #f3fafc; }
    .row-actions .delete-record {
      min-height: 32px;
      padding: 0 10px;
      color: #a33d36;
      font-size: 13px;
    }
    .site-state { display: flex; align-items: center; gap: 8px; white-space: nowrap; }
    .site-state-label {
      display: inline-flex;
      border-radius: 999px;
      padding: 3px 8px;
      background: var(--soft-bg);
      color: #40535f;
      font-size: 12px;
      font-weight: 700;
    }
    .site-state-label.is-queryable { background: var(--success-bg); color: var(--success-text); }
    .site-state-label.is-failed { background: var(--warning-bg); color: var(--warning-text); }
    .site-state-detail { color: var(--muted-text); font-size: 12px; }
    .job-title {
      min-width: 0;
      line-height: 1.45;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .job-cell .jd-toggle {
      flex: 0 0 auto;
    }
    .jd-panel-cell {
      padding: 0;
      max-width: none;
      overflow: visible;
      white-space: normal;
      text-overflow: clip;
      background: #fbfcfd;
    }
    .jd-panel {
      display: grid;
      gap: 14px;
      padding: 18px 20px 20px;
      border-top: 1px solid #dfe7ee;
      background: #fbfcfd;
    }
    .jd-panel-header {
      display: flex;
      align-items: flex-start;
      justify-content: space-between;
      gap: 16px;
    }
    .jd-title {
      margin: 0 0 6px;
      font-size: 18px;
      line-height: 1.35;
    }
    .jd-meta {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      color: #50616d;
      font-size: 13px;
    }
    .jd-meta span {
      border: 1px solid #d9e2ea;
      border-radius: 999px;
      padding: 3px 8px;
      background: #fff;
    }
    .jd-link {
      flex: 0 0 auto;
      display: inline-flex;
      align-items: center;
      min-height: 34px;
      padding: 0 12px;
      border: 1px solid #b8d5df;
      border-radius: 999px;
      color: #155e75;
      font-size: 14px;
      text-decoration: none;
      font-weight: 700;
      background: #f3fafc;
    }
    .jd-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 14px;
    }
    .jd-section {
      min-width: 0;
    }
    .jd-section h3 {
      margin: 0 0 8px;
      color: #22313b;
      font-size: 14px;
    }
    .jd-text {
      margin: 0;
      color: #2f3f4a;
      font-size: 14px;
      line-height: 1.65;
      white-space: pre-wrap;
    }
    .empty {
      padding: 24px 12px;
      color: #6b7780;
      text-align: center;
    }
    .is-success {
      background: var(--success-bg);
      color: var(--success-text);
    }
    .is-warning {
      background: var(--warning-bg);
      color: var(--warning-text);
    }
    .is-error {
      background: var(--danger-bg);
      color: var(--danger-text);
    }
    @media (max-width: 640px) {
      .app-shell {
        width: min(100% - 24px, 1180px);
        padding: 16px 0 28px;
      }
      .app-header {
        align-items: stretch;
        flex-direction: column;
      }
      #syncButton { width: 100%; }
      .panel-header {
        flex-direction: column;
      }
      .job-catalog-header { align-items:stretch; }
      .job-catalog-header > div { flex-basis:auto; }
      #syncJobCatalogButton { width:100%; }
      .job-catalog-stats { padding:12px 12px 0; }
      .opportunity-body { padding:14px 12px 14px; }
      .opportunity-toolbar {
        align-items:stretch;
      }
      .resume-body,
      .advice-grid,
      .annotation-workspace {
        grid-template-columns: 1fr;
      }
      .job-cell .job-title { max-width: 30ch; }
      .jd-grid { grid-template-columns: 1fr; }
      .jd-panel-header { flex-direction: column; }
      .jd-link { align-self: flex-start; }
    }
  </style>
</head>
<body data-theme="light">
  <main class="app-shell">
    <header class="app-header">
      <div class="title-block">
        <h1>校招进度</h1>
      </div>
      <button id="syncButton" type="button">同步</button>
    </header>
    <section class="status-bar" aria-live="polite">
      <p id="status">正在读取表格...</p>
      <span id="statusPill" class="status-pill">读取中</span>
    </section>
    <nav class="view-tabs" role="tablist" aria-label="Dashboard 视图">
      <button id="progressTab" class="view-tab" type="button" role="tab" aria-selected="true" aria-controls="progressPanel">投递进度</button>
      <button id="opportunitiesTab" class="view-tab" type="button" role="tab" aria-selected="false" aria-controls="opportunitiesPanel">行业机会</button>
      <button id="resumeTab" class="view-tab" type="button" role="tab" aria-selected="false" aria-controls="resumePanel">简历分析</button>
      <button id="capturePreviewTab" class="view-tab" type="button" role="tab" aria-selected="false" aria-controls="capturePreviewPanel">抓包检查</button>
    </nav>
    <section id="progressPanel" class="dashboard-panel tab-panel" aria-labelledby="progressTab" role="tabpanel">
      <div class="panel-header">
        <div>
          <h2 id="progressTitle">投递进度</h2>
          <p>登录在 Chrome 中完成；打开官网后，浏览和跳转时会自动采集并尝试更新。</p>
        </div>
      </div>
      <div class="table-wrap">
        <table>
          <thead id="tableHead"></thead>
          <tbody id="tableBody"></tbody>
        </table>
      </div>
      <nav id="tablePagination" class="table-pagination" aria-label="投递进度分页" hidden>
        <div class="table-page-controls">
          <button id="tablePrevPage" type="button" aria-label="上一页">‹</button>
          <div id="tablePageNumbers" class="table-page-numbers"></div>
          <button id="tableNextPage" type="button" aria-label="下一页">›</button>
        </div>
      </nav>
    </section>
    <section id="capturePreviewPanel" class="dashboard-panel tab-panel" aria-labelledby="capturePreviewTab" role="tabpanel" hidden>
      <div class="panel-header"><div><h2>抓包规则预览</h2><p>只读取本地抓包；显示接口结构和字段覆盖，不展示请求头、请求体或响应值，也不会导入数据。</p></div></div>
      <div class="capture-preview-body">
        <button id="refreshCapturePreviewButton" type="button">刷新预览</button>
        <div id="capturePreviewList" class="capture-preview-list" aria-live="polite"><p>点击“刷新预览”检查本地抓包。</p></div>
      </div>
    </section>
    <section id="opportunitiesPanel" class="dashboard-panel tab-panel" aria-labelledby="opportunitiesTab" role="tabpanel" hidden>
        <div class="panel-header job-catalog-header">
          <div>
            <h2 id="opportunitiesTitle">岗位表</h2>
            <p>数据来源：腾讯文档岗位表；最近同步时间单独显示。收藏和不投标记保存在本机，已投状态来自个人投递记录。</p>
            <p id="jobCatalogSyncInfo">尚未同步</p>
          </div>
          <button id="syncJobCatalogButton" type="button">同步岗位表</button>
        </div>
        <div id="jobCatalogStats" class="industry-tabs job-catalog-stats" aria-label="岗位统计"></div>
        <div class="opportunity-body">
          <div class="opportunity-toolbar">
            <input id="opportunitySearch" type="search" placeholder="搜索公司、岗位、城市">
            <select id="opportunityIndustry" aria-label="按行业筛选"><option value="">全部行业</option></select>
            <span id="opportunitySummary" class="opportunity-summary">正在读取岗位快照...</span>
          </div>
          <div class="filter-row">
            <p class="filter-label">筛选</p>
            <div id="industryTabs" class="industry-tabs" aria-label="行业筛选"></div>
          </div>
          <div id="opportunityList" class="opportunity-list"></div>
          <nav id="opportunityPagination" class="opportunity-pagination" aria-label="岗位分页" hidden>
            <button id="opportunityPrevPage" type="button" title="上一页" aria-label="上一页">‹</button>
            <span id="opportunityPageStatus" class="opportunity-page-status">1 / 1</span>
            <button id="opportunityNextPage" type="button" title="下一页" aria-label="下一页">›</button>
          </nav>
        </div>
      </section>
    <section id="resumePanel" class="dashboard-panel tab-panel" aria-labelledby="resumeTab" role="tabpanel" hidden>
      <div class="panel-header">
        <div>
          <h2>简历分析</h2>
        </div>
      </div>
      <div class="resume-body">
        <aside class="resume-sidebar">
          <div class="resume-actions">
            <button id="refreshCategoriesButton" type="button">刷新</button>
          </div>
          <div id="categoryList" class="category-list"></div>
        </aside>
        <section class="resume-main">
          <div class="resume-file-panel">
            <input id="resumeFile" type="file" accept=".txt,.md,text/plain,text/markdown">
            <p id="resumeFileName" class="resume-file-name">未选择文件</p>
            <div class="resume-toolbar">
              <button id="uploadResumeButton" type="button">上传</button>
              <button id="generateAdviceButton" type="button">简历分析</button>
              <button id="deleteResumeButton" type="button">重置</button>
            </div>
          </div>
          <div id="adviceOutput" class="advice-sections"></div>
        </section>
      </div>
    </section>
  </main>
  <script>
    const LEGACY_ADVICE_CACHE_KEYS = [
      "jobExcelResumeAdvice.v1",
      "jobExcelResumeAdvice.v2",
      "jobExcelResumeAdvice.v3",
    ];
    const OPPORTUNITY_PAGE_SIZE = 10;
    const TABLE_PAGE_SIZE = 10;
    const statusEl = document.querySelector("#status");
    const statusPill = document.querySelector("#statusPill");
    const statusBar = statusEl.closest(".status-bar");
    const button = document.querySelector("#syncButton");
    const progressTab = document.querySelector("#progressTab");
    const opportunitiesTab = document.querySelector("#opportunitiesTab");
    const resumeTab = document.querySelector("#resumeTab");
    const capturePreviewTab = document.querySelector("#capturePreviewTab");
    const progressPanel = document.querySelector("#progressPanel");
    const opportunitiesPanel = document.querySelector("#opportunitiesPanel");
    const resumePanel = document.querySelector("#resumePanel");
    const capturePreviewPanel = document.querySelector("#capturePreviewPanel");
    const refreshCapturePreviewButton = document.querySelector("#refreshCapturePreviewButton");
    const capturePreviewList = document.querySelector("#capturePreviewList");
    const syncJobCatalogButton = document.querySelector("#syncJobCatalogButton");
    const jobCatalogSyncInfo = document.querySelector("#jobCatalogSyncInfo");
    const opportunitySummary = document.querySelector("#opportunitySummary");
    const opportunitySearch = document.querySelector("#opportunitySearch");
    const opportunityIndustry = document.querySelector("#opportunityIndustry");
    const industryTabs = document.querySelector("#industryTabs");
    const opportunityList = document.querySelector("#opportunityList");
    const opportunityPagination = document.querySelector("#opportunityPagination");
    const opportunityPrevPage = document.querySelector("#opportunityPrevPage");
    const opportunityNextPage = document.querySelector("#opportunityNextPage");
    const opportunityPageStatus = document.querySelector("#opportunityPageStatus");
    const tableCount = document.querySelector("#tableCount");
    const tableHead = document.querySelector("#tableHead");
    const tableBody = document.querySelector("#tableBody");
    const tablePagination = document.querySelector("#tablePagination");
    const tablePrevPage = document.querySelector("#tablePrevPage");
    const tableNextPage = document.querySelector("#tableNextPage");
    const tablePageNumbers = document.querySelector("#tablePageNumbers");
    const refreshCategoriesButton = document.querySelector("#refreshCategoriesButton");
    const resumeCategoryCount = document.querySelector("#resumeCategoryCount");
    const categoryList = document.querySelector("#categoryList");
    const resumeFile = document.querySelector("#resumeFile");
    const resumeFileName = document.querySelector("#resumeFileName");
    const uploadResumeButton = document.querySelector("#uploadResumeButton");
    const generateAdviceButton = document.querySelector("#generateAdviceButton");
    const deleteResumeButton = document.querySelector("#deleteResumeButton");
    const adviceOutput = document.querySelector("#adviceOutput");
    let jdMatches = [];
    let opportunities = [];
    let companyRows = [];
    let jdCategories = [];
    let activeCategoryId = "";
    let expandedCategoryId = "";
    let activeAnchorId = "";
    let activeCommentId = "";
    let uploadedResumeText = "";
    let adviceCache = {};
    let activeIndustry = "待投";
    let lastSyncAt = "";
    let opportunityPage = 1;
    let tablePage = 1;
    let activeSyncStatus = "";
    let syncStatusMenuOpen = false;
    let currentTable = { headers: [], rows: [] };
    let expandedKey = "";
    let statusTimer = 0;
    let statusHideDeadline = 0;
    let statusRemaining = 0;
    let statusPaused = false;
    let statusHovering = false;
    let statusFocused = false;

    function showTab(name) {
      const showingProgress = name === "progress";
      const showingOpportunities = name === "opportunities";
      const showingResume = name === "resume";
      const showingCapturePreview = name === "capture-preview";
      progressTab.setAttribute("aria-selected", String(showingProgress));
      opportunitiesTab.setAttribute("aria-selected", String(showingOpportunities));
      resumeTab.setAttribute("aria-selected", String(showingResume));
      capturePreviewTab.setAttribute("aria-selected", String(showingCapturePreview));
      progressPanel.hidden = !showingProgress;
      opportunitiesPanel.hidden = !showingOpportunities;
      resumePanel.hidden = !showingResume;
      capturePreviewPanel.hidden = !showingCapturePreview;
      button.hidden = !showingProgress;
    }

    async function loadCapturePreview() {
      capturePreviewList.replaceChildren(Object.assign(document.createElement("p"), { textContent: "正在检查本地抓包…" }));
      refreshCapturePreviewButton.disabled = true;
      try {
        const response = await fetch("/api/capture-preview");
        const result = await response.json();
        if (!response.ok || !result.ok) throw new Error(result.error || "预览读取失败");
        capturePreviewList.replaceChildren();
        if (!result.captures.length) {
          capturePreviewList.append(Object.assign(document.createElement("p"), { textContent: "没有找到 latest 抓包文件。" }));
          return;
        }
        for (const capture of result.captures) {
          const card = document.createElement("article");
          card.className = "capture-preview-item";
          const title = document.createElement("h3");
          title.textContent = capture.readable ? `${capture.company || capture.capture} · ${capture.capture}` : `${capture.capture} · 无法读取`;
          card.append(title);
          if (!capture.readable) { capturePreviewList.append(card); continue; }
          const count = document.createElement("p");
          count.textContent = `请求 ${capture.requests} 条；个人投递候选 ${capture.candidates.length} 条`;
          card.append(count);
          if (!capture.candidates.length) {
            const empty = document.createElement("p");
            empty.textContent = "未发现带响应数据的个人投递候选接口。";
            card.append(empty);
          }
          for (const candidate of capture.candidates) {
            const endpoint = document.createElement("p");
            endpoint.textContent = `${candidate.method} ${candidate.path} · HTTP ${candidate.http_status ?? "未知"} · 响应${candidate.response_present ? "完整" : "缺失"}`;
            card.append(endpoint);
            const details = document.createElement("pre");
            const arrays = (candidate.arrays || []).map(item => `${item.path}: ${item.count} 条 [${item.sample_fields.join(", ")}]`);
            const lines = [`顶层字段：${(candidate.response_top_level || []).join(", ") || "无"}`, ...arrays];
            if (candidate.rule) {
              lines.push(`规则列表：${candidate.rule.items_path}；记录 ${candidate.records}，解析 ${candidate.parsed}，跳过 ${candidate.skipped}`);
              for (const [field, amount] of Object.entries(candidate.field_coverage || {})) lines.push(`${field}字段：${amount}/${candidate.records}`);
            } else {
              lines.push("未匹配当前内置规则");
            }
            details.textContent = lines.join("\\n");
            card.append(details);
          }
          capturePreviewList.append(card);
        }
      } catch (_error) {
        capturePreviewList.replaceChildren(Object.assign(document.createElement("p"), { textContent: "读取预览失败，请确认本地 Dashboard 可用。" }));
      } finally {
        refreshCapturePreviewButton.disabled = false;
      }
    }

    async function loadDashboard() {
      await Promise.all([
        loadProgressTable(),
        loadOpportunities(),
      ]);
      await loadCategories();
    }

    async function loadProgressTable() {
      const tableResponse = await fetch("/api/table");
      const tableResult = await tableResponse.json();
      if (!tableResult.ok) throw new Error(tableResult.error || "读取失败");
      jdMatches = tableResult.jd_matches.matches || [];
      currentTable = tableResult.table;
      tablePage = 1;
      renderTable(currentTable);
      setStatus("数据已加载", "已加载", "is-success");
    }

    async function loadOpportunities() {
      try {
        const response = await fetch("/api/job-catalog");
        const result = await response.json();
        if (!result.ok) throw new Error(result.error || "岗位快照读取失败");
        renderOpportunityState(result.catalog);
      } catch (error) {
        renderOpportunityError(error.message || "岗位快照读取失败");
      }
    }

    async function syncJobCatalog() {
      syncJobCatalogButton.disabled = true;
      try {
        setStatus("正在从腾讯文档读取岗位表……", "正在同步", "");
        const response = await fetch("/api/job-catalog/sync", {method:"POST",headers:{"content-type":"application/json"},body:"{}"});
        const result = await response.json();
        if (!response.ok || !result.ok) throw new Error(result.error || "同步失败");
        await loadOpportunities();
        setStatus(`同步完成：当前 ${companyRows.length} 家公司。本机标记已保留，个人投递记录未删除。`, "同步成功", "is-success");
      } catch (error) { setStatus(error.message || "同步失败，旧快照已保留。", "同步失败", "is-error"); }
      finally { syncJobCatalogButton.disabled = false; }
    }

    async function loadCategories() {
      const response = await fetch("/api/jd/categories");
      const result = await response.json();
      if (!result.ok) throw new Error(result.error || "岗位分类读取失败");
      jdCategories = result.categories || [];
      if (!activeCategoryId && jdCategories.length) activeCategoryId = jdCategories[0].id;
      renderCategories();
    }

    async function refreshCategories() {
      refreshCategoriesButton.disabled = true;
      setStatus("正在刷新", "分析中", "");
      try {
        const response = await fetch("/api/jd/categories/regenerate", { method: "POST" });
        const result = await response.json();
        if (!result.ok) throw new Error(result.error || "岗位分类生成失败");
        jdCategories = result.categories || [];
        activeCategoryId = jdCategories[0]?.id || "";
        renderCategories();
        setStatus("已刷新", "已刷新", "is-success");
      } catch (error) {
        setStatus(error.message, "失败", "is-error");
      } finally {
        refreshCategoriesButton.disabled = false;
      }
    }

    async function generateAdvice() {
      if (!activeCategoryId) {
        setStatus("请先选择或刷新岗位分类", "待选择", "is-warning");
        return;
      }
      const categoryId = activeCategoryId;
      const category = jdCategories.find(item => item.id === categoryId);
      const text = uploadedResumeText.trim();
      if (!text) {
        setStatus("请先上传简历文件", "待上传", "is-warning");
        return;
      }
      generateAdviceButton.disabled = true;
      adviceOutput.replaceChildren(renderAdviceEmpty("制作中..."));
      setStatus("正在分析", "生成中", "");
      try {
        const response = await fetch("/api/resume/category-advice", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ category_id: categoryId, resume_text: text }),
        });
        const result = await response.json();
        if (!result.ok) throw new Error(result.error || "建议生成失败");
        result.advice.category_id = categoryId;
        result.advice.category_label = category?.label || "";
        adviceCache[categoryId] = {
          category_id: categoryId,
          category_label: category?.label || "",
          advice: result.advice,
          saved_at: new Date().toISOString(),
        };
        activeAnchorId = "";
        activeCommentId = "";
        if (activeCategoryId === categoryId) {
          renderAdvice(result.advice);
          setStatus("分析完成", "已生成", "is-success");
        } else {
          setStatus("分析已暂存", "已生成", "is-success");
        }
      } catch (error) {
        if (activeCategoryId === categoryId) {
          adviceOutput.replaceChildren(renderAdviceEmpty(error.message));
        }
        setStatus(error.message, "失败", "is-error");
      } finally {
        generateAdviceButton.disabled = false;
      }
    }

    function renderCategories() {
      categoryList.replaceChildren();
      if (!jdCategories.length) {
        categoryList.appendChild(renderAdviceEmpty("还没有岗位分类，点击刷新分类。"));
        return;
      }
      for (const category of jdCategories) {
        const item = document.createElement("article");
        item.className = "category-item";
        item.setAttribute("aria-selected", String(category.id === activeCategoryId));
        item.tabIndex = 0;
        item.addEventListener("click", () => {
          activeCategoryId = category.id;
          expandedCategoryId = expandedCategoryId === category.id ? "" : category.id;
          activeAnchorId = "";
          activeCommentId = "";
          renderCategories();
          renderCachedAdvice();
        });
        const title = document.createElement("h3");
        title.textContent = category.label;
        item.appendChild(title);
        if (expandedCategoryId === category.id) {
          const summary = document.createElement("p");
          summary.textContent = category.summary || "暂无描述";
          item.appendChild(summary);
        }
        categoryList.appendChild(item);
      }
      renderCachedAdvice();
    }

    function renderCachedAdvice() {
      const cached = adviceCache[activeCategoryId];
      if (!cached || cached.category_id !== activeCategoryId || cached.advice?.category_id !== activeCategoryId) {
        adviceOutput.replaceChildren();
        return;
      }
      renderAdvice(cached.advice);
    }

    function renderAdvice(advice) {
      adviceOutput.replaceChildren();
      if (!advice) {
        adviceOutput.appendChild(renderAdviceEmpty("没有生成建议。"));
        return;
      }
      const sections = advice.sections || [];
      const comments = advice.comments || [];
      const visibleComments = comments.filter(comment => !isHiddenResumeSection(sections.find(section => section.anchor_id === comment.anchor_id)));
      const annotatedSections = sections.filter(section =>
        !isHiddenResumeSection(section) && visibleComments.some(comment => comment.anchor_id === section.anchor_id)
      );
      if (!annotatedSections.some(section => section.anchor_id === activeAnchorId)) {
        activeAnchorId = annotatedSections[0]?.anchor_id || "";
        activeCommentId = "";
      }
      if (activeCommentId && !visibleComments.some(comment => comment.id === activeCommentId && comment.anchor_id === activeAnchorId)) {
        activeCommentId = "";
      }

      const decision = advice.delivery_decision || {};
      const overview = document.createElement("article");
      overview.className = "advice-item";
      const pill = document.createElement("span");
      pill.className = `decision-pill ${decision.decision === "recommend_apply" ? "recommend" : "revise"}`;
      pill.textContent = decision.label || "建议修改";
      overview.appendChild(pill);
      const title = document.createElement("h3");
      title.textContent = cleanSuggestedName(advice.resume_version?.suggested_name || "方向简历建议");
      overview.appendChild(title);
      appendParagraph(overview, advice.resume_version?.reason || decision.reason || advice.resume_version?.positioning || "");
      adviceOutput.appendChild(overview);

      const pageIndex = Math.max(0, annotatedSections.findIndex(section => section.anchor_id === activeAnchorId));
      const layout = document.createElement("section");
      layout.className = "annotation-layout";
      layout.appendChild(renderPageNav(advice, annotatedSections, pageIndex));
      const workspace = document.createElement("section");
      workspace.className = "annotation-workspace";
      workspace.appendChild(renderResumePaper(annotatedSections, visibleComments, pageIndex));
      workspace.appendChild(renderCommentPanel(advice, annotatedSections, visibleComments));
      layout.appendChild(workspace);
      adviceOutput.appendChild(layout);
    }

    function renderResumePaper(annotatedSections, comments, pageIndex) {
      const block = document.createElement("article");
      block.className = "resume-paper";
      if (!annotatedSections.length) {
        appendParagraph(block, "暂无批注页");
        return block;
      }
      const section = annotatedSections[pageIndex] || annotatedSections[0];
      const sectionComments = comments.filter(comment => comment.anchor_id === section.anchor_id);

      const header = document.createElement("div");
      header.className = "resume-page-header";
      const titleBlock = document.createElement("div");
      titleBlock.className = "resume-page-title";
      const heading = document.createElement("h3");
      heading.textContent = sectionDisplayTitle(section);
      titleBlock.appendChild(heading);
      if (section.subtitle) {
        const subtitle = document.createElement("p");
        subtitle.className = "section-subtitle";
        subtitle.textContent = section.subtitle;
        titleBlock.appendChild(subtitle);
      }
      header.appendChild(titleBlock);
      block.appendChild(header);

      const card = document.createElement("section");
      card.className = "resume-doc-section is-active";
      card.appendChild(renderResumeMarkdown(section.raw_text || "", sectionComments));
      block.appendChild(card);
      return block;
    }

    function renderPageNav(advice, annotatedSections, pageIndex) {
      const nav = document.createElement("div");
      nav.className = "annotation-toolbar";
      if (!annotatedSections.length) return nav;
      const prev = renderSmallButton("‹", () => {
        const target = annotatedSections[Math.max(0, pageIndex - 1)];
        activeAnchorId = target.anchor_id;
        activeCommentId = "";
        renderAdvice(advice);
      }, "上一页");
      prev.disabled = pageIndex <= 0;
      nav.appendChild(prev);
      for (const item of pageItems(pageIndex, annotatedSections.length)) {
        if (item === "ellipsis") {
          const ellipsis = document.createElement("span");
          ellipsis.className = "page-ellipsis";
          ellipsis.textContent = "...";
          nav.appendChild(ellipsis);
          continue;
        }
        const pageButton = renderSmallButton(String(item + 1), () => {
          activeAnchorId = annotatedSections[item].anchor_id;
          activeCommentId = "";
          renderAdvice(advice);
        }, `第 ${item + 1} 页`);
        if (item === pageIndex) pageButton.setAttribute("aria-current", "page");
        nav.appendChild(pageButton);
      }
      const next = renderSmallButton("›", () => {
        const target = annotatedSections[Math.min(annotatedSections.length - 1, pageIndex + 1)];
        activeAnchorId = target.anchor_id;
        activeCommentId = "";
        renderAdvice(advice);
      }, "下一页");
      next.disabled = pageIndex >= annotatedSections.length - 1;
      nav.appendChild(next);
      return nav;
    }

    function pageItems(current, total) {
      if (total <= 7) return Array.from({ length: total }, (_item, index) => index);
      const pages = new Set([0, total - 1, current - 1, current, current + 1]);
      if (current <= 2) {
        pages.add(1);
        pages.add(2);
        pages.add(3);
      }
      if (current >= total - 3) {
        pages.add(total - 2);
        pages.add(total - 3);
        pages.add(total - 4);
      }
      const sorted = [...pages].filter(index => index >= 0 && index < total).sort((a, b) => a - b);
      const result = [];
      for (const page of sorted) {
        if (result.length && page - result[result.length - 1] > 1) result.push("ellipsis");
        result.push(page);
      }
      return result;
    }

    function renderCommentPanel(advice, annotatedSections, comments) {
      const block = document.createElement("article");
      block.className = "advice-item comment-panel";
      const activeSection = annotatedSections.find(section => section.anchor_id === activeAnchorId);
      const pageComments = activeSection
        ? comments.filter(comment => comment.anchor_id === activeSection.anchor_id)
        : [];
      const activeIndex = pageComments.findIndex(comment => comment.id === activeCommentId);
      const active = activeIndex >= 0 ? pageComments[activeIndex] : null;
      if (active) {
        const row = document.createElement("div");
        row.className = "comment-title-row";
        const title = document.createElement("h3");
        title.textContent = "批注";
        row.appendChild(title);
        row.appendChild(renderSmallButton("全部", () => {
          activeCommentId = "";
          renderAdvice(advice);
        }, "查看全部批注"));
        block.appendChild(row);
        block.appendChild(renderCommentCard(advice, active, activeIndex + 1));
        return block;
      }

      const title = document.createElement("h3");
      title.textContent = "批注";
      block.appendChild(title);
      if (!pageComments.length) {
        appendParagraph(block, "暂无批注");
        return block;
      }
      const list = document.createElement("div");
      list.className = "comment-list";
      for (const [index, comment] of pageComments.entries()) {
        const item = document.createElement("div");
        item.className = "comment-card";
        if (comment.status === "done") item.classList.add("is-done");
        if (comment.status === "ignored") item.classList.add("is-ignored");
        item.addEventListener("click", () => {
          activeAnchorId = comment.anchor_id;
          activeCommentId = comment.id;
          renderAdvice(advice);
        });
        const row = document.createElement("div");
        row.className = "comment-title-row";
        const meta = document.createElement("div");
        meta.className = "comment-meta";
        meta.appendChild(renderCommentIndex(index + 1));
        const heading = document.createElement("h3");
        heading.textContent = comment.title || "批注";
        meta.appendChild(heading);
        row.appendChild(meta);
        const badge = document.createElement("span");
        badge.className = `comment-badge ${comment.priority || "should"}`;
        badge.textContent = priorityLabel(comment.priority);
        row.appendChild(badge);
        item.appendChild(row);
        appendParagraphWithClass(item, comment.summary || "", "comment-summary");
        list.appendChild(item);
      }
      block.appendChild(list);
      return block;
    }

    function renderCommentCard(advice, comment, index = 1) {
      const card = document.createElement("div");
      card.className = "comment-card";
      if (comment.status === "done") card.classList.add("is-done");
      if (comment.status === "ignored") card.classList.add("is-ignored");

      const row = document.createElement("div");
      row.className = "comment-title-row";
      const meta = document.createElement("div");
      meta.className = "comment-meta";
      meta.appendChild(renderCommentIndex(index));
      const heading = document.createElement("h3");
      heading.textContent = comment.title || "批注";
      meta.appendChild(heading);
      row.appendChild(meta);
      const badge = document.createElement("span");
      badge.className = `comment-badge ${comment.priority || "should"}`;
      badge.textContent = priorityLabel(comment.priority);
      row.appendChild(badge);
      card.appendChild(row);

      appendLabel(card, "问题");
      appendParagraphWithClass(card, comment.summary || "", "comment-summary");
      if ((comment.actions || []).length) {
        appendLabel(card, "建议");
        card.appendChild(renderBulletList(comment.actions || []));
      }
      if (comment.rewrite?.suggested) {
        appendLabel(card, "建议改写");
        const rewrite = document.createElement("div");
        rewrite.className = "rewrite-block";
        rewrite.textContent = comment.rewrite.suggested;
        card.appendChild(rewrite);
      }
      if (comment.details?.risk) {
        appendLabel(card, "风险");
        appendParagraphWithClass(card, comment.details.risk, "comment-detail");
      }

      const actions = document.createElement("div");
      actions.className = "comment-actions";
      if (comment.rewrite?.suggested) {
        actions.appendChild(renderSmallButton("复制改写", () => copyText(comment.rewrite.suggested), "复制改写"));
      }
      actions.appendChild(renderSmallButton("✓", () => updateCommentStatus(advice, comment.id, "done"), "解决", "icon-action"));
      actions.appendChild(renderSmallButton("×", () => updateCommentStatus(advice, comment.id, "ignored"), "忽略", "icon-action"));
      card.appendChild(actions);
      return card;
    }

    function renderSmallButton(label, onClick, title = "", className = "") {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = label;
      if (title) button.title = title;
      if (className) button.className = className;
      button.addEventListener("click", onClick);
      return button;
    }

    function updateCommentStatus(advice, commentId, status) {
      for (const comment of advice.comments || []) {
        if (comment.id === commentId) comment.status = status;
      }
      if (adviceCache[activeCategoryId]) {
        adviceCache[activeCategoryId].advice = advice;
      }
      renderAdvice(advice);
    }

    function cleanSuggestedName(name) {
      return String(name || "")
        .replace(/^[\u4e00-\u9fa5]{2,4}\\s*[-—|｜]\\s*/, "")
        .replace(/^[\u4e00-\u9fa5]{2,4}\\s+/, "")
        .trim() || "方向简历建议";
    }

    function sectionDisplayTitle(section) {
      const title = String(section?.title || "未命名段落");
      if (section?.kind === "internship_project" || section?.kind === "internship") {
        return title.split(/\\s+-\\s+/)[0] || title;
      }
      return title;
    }

    function isHiddenResumeSection(section) {
      return !section || section.kind === "basic" || section.anchor_id === "basic:info";
    }

    function renderCommentIndex(value) {
      const marker = document.createElement("span");
      marker.className = "comment-index";
      marker.textContent = String(value);
      return marker;
    }

    function appendLabel(parent, text) {
      const label = document.createElement("p");
      label.className = "comment-section-label";
      label.textContent = text;
      parent.appendChild(label);
    }

    function renderBulletList(items) {
      const list = document.createElement("ul");
      list.className = "comment-bullets";
      for (const item of items) {
        const li = document.createElement("li");
        li.textContent = item;
        list.appendChild(li);
      }
      return list;
    }

    function renderResumeMarkdown(text, comments) {
      const container = document.createElement("div");
      container.className = "resume-doc-text";
      const normalized = unescapeMarkdown(text);
      const normalizedComments = (comments || []).map(comment => ({
        ...comment,
        target_quote: unescapeMarkdown(comment.target_quote || ""),
      }));
      const lines = normalized.split(/\\r?\\n/);
      let list = null;
      let listType = "";
      const closeList = () => {
        if (list) {
          container.appendChild(list);
          list = null;
          listType = "";
        }
      };
      for (const line of lines) {
        const trimmed = line.trim();
        if (!trimmed) {
          closeList();
          continue;
        }
        const heading = trimmed.match(/^#{1,4}\\s+(.+)$/);
        if (heading) {
          closeList();
          const h = document.createElement("h4");
          h.appendChild(renderHighlightedText(heading[1], normalizedComments));
          container.appendChild(h);
          continue;
        }
        const bullet = trimmed.match(/^[-*]\\s+(.+)$/);
        if (bullet) {
          if (!list || listType !== "ul") {
            closeList();
            list = document.createElement("ul");
            listType = "ul";
          }
          const li = document.createElement("li");
          li.appendChild(renderHighlightedText(bullet[1], normalizedComments));
          list.appendChild(li);
          continue;
        }
        const ordered = trimmed.match(/^\\d+[.)]\\s+(.+)$/);
        if (ordered) {
          if (!list || listType !== "ol") {
            closeList();
            list = document.createElement("ol");
            listType = "ol";
          }
          const li = document.createElement("li");
          li.appendChild(renderHighlightedText(ordered[1], normalizedComments));
          list.appendChild(li);
          continue;
        }
        closeList();
        const p = document.createElement("p");
        p.appendChild(renderHighlightedText(trimmed, normalizedComments));
        container.appendChild(p);
      }
      closeList();
      if (!container.childNodes.length) appendParagraph(container, "暂无原文");
      return container;
    }

    function unescapeMarkdown(text) {
      return String(text || "").replace(/\\\\([\\-*_[\\]()`])/g, "$1");
    }

    function renderHighlightedText(text, comments) {
      const fragment = document.createDocumentFragment();
      const quotes = [...new Set((comments || []).map(comment => comment.target_quote).filter(Boolean))]
        .filter(quote => text.includes(quote))
        .sort((a, b) => text.indexOf(a) - text.indexOf(b));
      let cursor = 0;
      for (const quote of quotes) {
        const matchIndex = text.indexOf(quote, cursor);
        if (matchIndex < 0) continue;
        const bounds = expandHighlightBounds(text, matchIndex, matchIndex + quote.length);
        appendInlineMarkdown(fragment, text.slice(cursor, bounds.start));
        const mark = document.createElement("span");
        mark.className = "quote-highlight";
        appendInlineMarkdown(mark, text.slice(bounds.start, bounds.end));
        fragment.appendChild(mark);
        cursor = bounds.end;
      }
      appendInlineMarkdown(fragment, text.slice(cursor));
      return fragment;
    }

    function expandHighlightBounds(text, start, end) {
      const open = text.lastIndexOf("**", start);
      const close = text.indexOf("**", end);
      if (open < 0 || close < 0) return { start, end };
      const delimitersBeforeOpen = (text.slice(0, open).match(/\\*\\*/g) || []).length;
      if (delimitersBeforeOpen % 2 !== 0) return { start, end };
      const delimitersInside = (text.slice(open + 2, close).match(/\\*\\*/g) || []).length;
      if (delimitersInside !== 0) return { start, end };
      return { start: open, end: close + 2 };
    }

    function appendInlineMarkdown(parent, text) {
      let cursor = 0;
      while (cursor < text.length) {
        const start = text.indexOf("**", cursor);
        if (start < 0) {
          parent.appendChild(document.createTextNode(text.slice(cursor)));
          return;
        }
        const end = text.indexOf("**", start + 2);
        if (end < 0) {
          parent.appendChild(document.createTextNode(text.slice(cursor)));
          return;
        }
        if (start > cursor) {
          parent.appendChild(document.createTextNode(text.slice(cursor, start)));
        }
        const strong = document.createElement("strong");
        strong.textContent = text.slice(start + 2, end);
        parent.appendChild(strong);
        cursor = end + 2;
      }
    }

    async function copyText(text) {
      try {
        await navigator.clipboard.writeText(text);
        setStatus("已复制改写", "已复制", "is-success");
      } catch (_error) {
        setStatus("复制失败，请手动选择文本", "失败", "is-error");
      }
    }

    function priorityLabel(priority) {
      if (priority === "must") return "必改";
      if (priority === "optional") return "可选";
      return "建议";
    }

    function renderAdviceEmpty(message) {
      const empty = document.createElement("p");
      empty.className = "empty";
      empty.textContent = message;
      return empty;
    }

    function appendParagraph(parent, text) {
      if (!text) return;
      const p = document.createElement("p");
      p.textContent = text;
      parent.appendChild(p);
    }

    function appendParagraphWithClass(parent, text, className) {
      if (!text) return;
      const p = document.createElement("p");
      p.className = className;
      p.textContent = text;
      parent.appendChild(p);
    }

    function clearLegacyAdviceCache() {
      try {
        for (const key of LEGACY_ADVICE_CACHE_KEYS) {
          localStorage.removeItem(key);
        }
      } catch (_error) {
      }
    }

    async function syncNow() {
      button.disabled = true;
      setStatus("同步中...", "同步中", "");
      try {
        const response = await fetch("/api/sync", { method: "POST" });
        let result = await response.json();
        if (!response.ok || !result.ok) {
          const error = new Error(result.error || "同步失败");
          error.diagnosticsSaved = result.diagnostics_saved;
          error.diagnosticsId = result.diagnostics_id;
          throw error;
        }
        if (result.job_id) {
          const jobId = result.job_id;
          while (true) {
            await new Promise(resolve => window.setTimeout(resolve, 650));
            const pollResponse = await fetch(`/api/sync/jobs/${encodeURIComponent(jobId)}`);
            const pollResult = await pollResponse.json();
            if (!pollResponse.ok || !pollResult.ok) throw new Error(pollResult.error || "无法读取同步进度");
            const job = pollResult.job;
            if (job.state === "completed") {
              result = { ok: true, ...job.result };
              break;
            }
            if (job.state === "failed") {
              const error = new Error(job.error || "同步失败");
              error.diagnosticsSaved = job.diagnostics_saved;
              error.diagnosticsId = job.diagnostics_id;
              throw error;
            }
            const progress = job.progress || {};
            const done = Number(progress.completed || 0);
            const total = Number(progress.total || 0);
            const company = progress.company ? `：${progress.company}` : "";
            setStatus(
              total ? `正在并发查询 ${done}/${total} 家公司${company}` : "正在准备同步任务…",
              "同步中", ""
            );
          }
        }
        jdMatches = result.jd_matches.matches || [];
        currentTable = result.table;
        tablePage = 1;
        renderTable(currentTable);
        renderOpportunities();
        const status = result.summary?.result_status || "success";
        const partial = status === "partial" || status === "warning";
        const failed = status === "failed";
        const logMissing = result.summary?.diagnostics_saved === false;
        const failures = result.summary?.failure_details || [];
        const issueDetails = failures.length
          ? failures.slice(0, 4).map(item => `• ${item.company}：${item.category}（${item.message}）`).join(String.fromCharCode(10))
          : (result.summary?.messages || []).slice(0, 4).map(item => `• ${item}`).join(String.fromCharCode(10));
        const issueSuffix = issueDetails ? `\n失败原因：\n${issueDetails}` : "";
        const statusMessage = failed ? (logMissing
            ? "同步失败，没有查询结果写入；原进度已保留，诊断日志也未保存。"
            : "同步失败，没有查询结果写入；原进度已保留。请查看本地诊断日志。")
            : partial ? (logMissing
            ? "同步部分完成，成功结果已保存；日志未保存，请检查本机存储。"
            : "同步部分完成，成功结果已保存；失败项目保留原值。请查看本地诊断日志。")
            : (logMissing
              ? "数据库已更新，但诊断日志未保存；请检查本机存储。"
              : "官网进度查询完成，数据库已更新。");
        setStatus(
          statusMessage + (failed || partial ? issueSuffix : ""),
          failed ? "同步失败" : partial ? "部分完成" : logMissing ? "已更新" : "完成",
          failed ? "is-error" : partial || logMissing ? "is-warning" : "is-success"
        );
      } catch (error) {
        const message = error.diagnosticsSaved === true
          ? "同步失败，详情已记入本地日志。"
          : error.diagnosticsSaved === false
            ? "同步失败，日志未能保存；请检查本地存储。"
            : "无法连接本地助手，请确认 Dashboard 正在运行。";
        setStatus(message, "同步失败", "is-error");
      } finally {
        button.disabled = false;
      }
    }

    function renderOpportunityState(payload) {
      opportunities = payload.rows || [];
      opportunities = opportunities.filter(item => item.active !== false);
      companyRows = groupOpportunityCompanies(opportunities);
      lastSyncAt = payload.synced_at || "";
      const syncDate = lastSyncAt ? new Date(lastSyncAt).toLocaleString("zh-CN") : "尚未同步";
      jobCatalogSyncInfo.textContent = `上次同步：${syncDate}；共 ${companyRows.length} 家公司`;
      opportunitySummary.textContent = companyRows.length ? `${companyRows.length} 家公司` : "尚无本地快照，请点击“同步岗位表”。";
      renderIndustryTabs();
      const selectedIndustry = opportunityIndustry.value;
      opportunityIndustry.replaceChildren(new Option("全部行业", ""));
      const industries = [...new Set(opportunities.map(item => item.industry).filter(Boolean))].sort();
      for (const industry of industries) opportunityIndustry.add(new Option(industry, industry));
      if (!industries.length) opportunityIndustry.add(new Option("暂无可用行业", "", true, true));
      opportunityIndustry.value = industries.includes(selectedIndustry) ? selectedIndustry : "";
      renderOpportunities();
    }

    function groupOpportunityCompanies(rows) {
      const groups = new Map();
      for (const item of rows) {
        const key = item.company_group_key || normalize(item.company);
        if (!key) continue;
        const label = item.company_display_name || item.company;
        if (!groups.has(key)) groups.set(key, {company:label, records:[]});
        const group = groups.get(key);
        if (label && label.length < group.company.length) group.company = label;
        group.records.push(item);
      }
      return [...groups.values()].sort((a,b) => a.company.localeCompare(b.company,"zh-CN"));
    }

    function uniqueText(values) {
      return [...new Set(values.map(value => String(value || "").trim()).filter(Boolean))];
    }

    function renderOpportunityError(message) { opportunitySummary.textContent = message; }

    function renderIndustryTabs() {
      industryTabs.replaceChildren();
      const filters = ["待投", "全部", "有内推", "收藏", "已投", "已排除"];
      for (const label of filters) {
        const chip = document.createElement("button");
        chip.type = "button"; chip.className = "industry-chip"; chip.textContent = label;
        chip.setAttribute("aria-pressed", String(activeIndustry === label));
        chip.addEventListener("click", () => { activeIndustry = label; opportunityPage = 1; renderIndustryTabs(); renderOpportunities(); });
        industryTabs.appendChild(chip);
      }
      renderOpportunityStats();
    }

    function renderOpportunityStats() {
      const stats = document.querySelector("#jobCatalogStats");
      const statItems = [
        ["公司总数", companyRows.length, "全部"],
        ["待投", companyRows.filter(group => group.records.some(item => !item.applied && item.mark !== "不投")).length, "待投"],
        ["已投", new Set(companyRows.flatMap(group => group.records.flatMap(item => item.application_company_matches?.length ? item.application_company_matches : (item.application_linked ? [group.company] : [])))).size, "已投"],
        ["有内推", companyRows.filter(group => group.records.some(item => item.referral)).length, "有内推"],
        ["收藏", companyRows.filter(group => group.records.some(item => item.mark === "收藏")).length, "收藏"],
      ];
      stats.replaceChildren(...statItems.map(([label, count, filter]) => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "industry-chip";
        button.textContent = `${label} ${count}`;
        button.setAttribute("aria-pressed", String(activeIndustry === filter));
        button.addEventListener("click", () => {
          activeIndustry = filter;
          opportunityPage = 1;
          renderIndustryTabs();
          renderOpportunities();
        });
        return button;
      }));
    }

    function renderOpportunities() {
      const query = normalize(opportunitySearch.value);
      const filtered = companyRows.map(group => ({group, records:group.records})).filter(({group,records}) => {
        if (!records.length) return false;
        if (activeIndustry === "待投" && !records.some(item => !item.applied && item.mark !== "不投")) return false;
        if (activeIndustry === "有内推" && !records.some(item => item.referral)) return false;
        if (activeIndustry === "收藏" && !records.some(item => item.mark === "收藏")) return false;
        if (activeIndustry === "已投" && !records.some(item => item.applied)) return false;
        if (activeIndustry === "已排除" && !records.some(item => item.mark === "不投")) return false;
        if (opportunityIndustry.value && !records.some(item => item.industry === opportunityIndustry.value)) return false;
        const searchable = `${group.company} ${records.map(item => `${item.company} ${item.job} ${item.location}`).join(" ")}`;
        return !query || normalize(searchable).includes(query);
      });
      const totalPages = Math.max(1, Math.ceil(filtered.length / OPPORTUNITY_PAGE_SIZE));
      opportunityPage = Math.min(Math.max(1, opportunityPage), totalPages);
      const visible = filtered.slice((opportunityPage - 1) * OPPORTUNITY_PAGE_SIZE, opportunityPage * OPPORTUNITY_PAGE_SIZE);
      renderOpportunityPagination(filtered.length, totalPages);
      const wrap = document.createElement("div"); wrap.className = "job-catalog-table-wrap";
      const table = document.createElement("table"); table.className = "job-catalog-table";
      table.innerHTML = "<thead><tr><th>公司</th><th>截止</th><th>城市</th><th>内推</th><th>投递</th><th>标记</th></tr></thead>";
      const body = document.createElement("tbody");
      for (const item of visible) body.appendChild(renderOpportunityItem(item.group, item.records));
      if (!visible.length) { const tr = document.createElement("tr"), td = document.createElement("td"); td.colSpan = 6; td.textContent = "没有匹配的公司"; tr.append(td); body.append(tr); }
      table.append(body); wrap.append(table); opportunityList.replaceChildren(wrap);
    }

    function renderOpportunityPagination(total, totalPages) {
      opportunityPagination.hidden = total <= OPPORTUNITY_PAGE_SIZE;
      opportunityPageStatus.textContent = `${Math.min(opportunityPage, totalPages)} / ${totalPages}`;
      opportunityPrevPage.disabled = opportunityPage <= 1; opportunityNextPage.disabled = opportunityPage >= totalPages;
    }

    function renderOpportunityItem(group, records) {
      const tr = document.createElement("tr");
      const company = document.createElement("td");
      const companyName = document.createElement("strong"); companyName.className = "company-name"; companyName.textContent = group.company || "—";
      const introductions = uniqueText(group.records.map(item => item.note));
      companyName.title = introductions.join("\\n\\n") || group.company || "";
      company.title = companyName.title;
      company.append(companyName);
      const types = uniqueText(group.records.map(item => item.type));
      if (types.length) { const tag = document.createElement("small"); tag.className = "job-tag"; tag.textContent = types.join("、"); company.append(tag); }
      const deadlines = uniqueText(records.map(item => formatDeadline(item.deadline)));
      const deadline = document.createElement("td"); deadline.className = "job-deadline"; deadline.title = deadlines.join("、");
      const deadlineText = document.createElement("span"); deadlineText.className = "job-cell-text"; deadlineText.textContent = deadlines.length ? deadlines.join("、") : "未提供"; deadline.append(deadlineText);
      const cities = uniqueText(records.map(item => item.location));
      const city = document.createElement("td"); city.title = cities.join("、");
      const cityText = document.createElement("span"); cityText.className = "job-cell-text"; cityText.textContent = cities.length ? cities.join("、") : "—"; city.append(cityText);
      const referrals = uniqueText(records.map(item => item.referral));
      const referral = document.createElement("td"); referral.title = referrals.join("、");
      const referralText = document.createElement("span"); referralText.className = "job-cell-text"; referralText.textContent = referrals.length ? referrals.join("、") : "—"; referral.append(referralText);
      const apply = document.createElement("td");
      const links = uniqueText(records.map(item => item.apply_url).filter(value => /^https?:\\/\\//i.test(value || "")));
      if (links.length === 1) { const link = document.createElement("a"); link.href = links[0]; link.target = "_blank"; link.rel = "noreferrer"; link.textContent = "去投递 ↗"; apply.append(link); }
        else if (links.length > 1) { apply.textContent = "多个投递链接"; apply.className = "job-apply-hint"; apply.title = "该公司有多个投递链接，请在个人进度中维护具体岗位记录。"; }
      const mark = document.createElement("td");
      const actions = document.createElement("div"); actions.className = "job-mark-actions";
      for (const value of ["收藏", "已投", "不投"]) {
        const markedCount = records.filter(item => item.mark === value).length;
        const allMarked = records.length > 0 && markedCount === records.length;
        const appliedAction = value === "已投";
        const companyApplied = records.some(item => item.applied);
        const label = value === "收藏" ? (allMarked ? "★" : "☆") : appliedAction ? (companyApplied ? "个人进度已投" : "标记已投") : "不投";
        const button = document.createElement("button"); button.type = "button"; button.textContent = label;
        if (records.some(item => item.mark === value) && value !== "已投") button.className = "is-active";
        const ambiguousApplied = appliedAction && (records.length !== 1 || companyApplied || !records[0].job);
        if (ambiguousApplied) {
          button.disabled = true;
          button.setAttribute("aria-label", companyApplied
            ? "个人进度中已有该公司的投递记录，已投状态以个人进度为准"
            : records.length !== 1
              ? "该公司包含多个岗位，为避免错配，请在个人进度中维护投递记录"
              : !records[0].job
                ? "来源未提供岗位名，无法关联投递记录"
                : "该岗位已关联投递记录");
        }
        button.addEventListener("click", async () => {
          const endpoint = appliedAction ? "/api/job-catalog/applied" : "/api/job-catalog/mark";
          const body = appliedAction ? {id:records[0].id,company:records[0].company,job:records[0].job} : {company_key:records[0].company_group_key,mark:allMarked?"":value};
          const response = await fetch(endpoint,{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify(body)}); const result=await response.json();
          if(!result.ok){setStatus(result.error,"保存失败","is-error");return;}
          await loadOpportunities();
        }); actions.append(button);
      }
      mark.append(actions);
      tr.append(company,deadline,city,referral,apply,mark); return tr;
    }

    function formatDeadline(value) {
      if (!value) return "未提供";
      const normalized = String(value).trim();
      if (/长期|常年|持续|不限/.test(normalized)) return normalized;
      const parsed = new Date(normalized);
      if (Number.isNaN(parsed.getTime())) return normalized;
      return parsed.getTime() < Date.now() ? `已截止 ${parsed.toLocaleDateString("zh-CN")}` : parsed.toLocaleDateString("zh-CN");
    }

    function renderTable(table) {
      tableHead.replaceChildren();
      tableBody.replaceChildren();
      const statusIndex = (table.headers || []).indexOf("同步状态");
      const availableStatuses = [...new Set((table.rows || []).map(values => String(values[statusIndex] || "未接入")))]
        .sort((left, right) => left.localeCompare(right, "zh-CN"));
      if (!availableStatuses.includes(activeSyncStatus) && activeSyncStatus) {
        activeSyncStatus = "";
        syncStatusMenuOpen = false;
      }
      table = visibleTable(table);
      const totalPages = Math.max(1, Math.ceil(table.rows.length / TABLE_PAGE_SIZE));
      tablePage = Math.min(Math.max(1, tablePage), totalPages);
      const start = (tablePage - 1) * TABLE_PAGE_SIZE;
      const visibleRows = table.rows.slice(start, start + TABLE_PAGE_SIZE);
      renderTablePagination(table.rows.length, totalPages);

      const headerRow = document.createElement("tr");
      for (const header of table.headers) {
        const th = document.createElement("th");
        if (header === "同步状态") {
          th.classList.add("sync-status-th");
          const label = document.createElement("div");
          label.className = "sync-status-header";
          const text = document.createElement("span");
          text.textContent = header;
          const toggle = document.createElement("button");
          toggle.className = "sync-status-filter-toggle";
          if (activeSyncStatus) toggle.classList.add("is-filtered");
          toggle.type = "button";
          toggle.textContent = "▾";
          toggle.title = activeSyncStatus ? `按同步状态筛选：${activeSyncStatus}` : "按同步状态筛选";
          toggle.setAttribute("aria-label", toggle.title);
          toggle.setAttribute("aria-haspopup", "true");
          toggle.setAttribute("aria-expanded", String(syncStatusMenuOpen));
          toggle.addEventListener("click", event => {
            event.stopPropagation();
            syncStatusMenuOpen = !syncStatusMenuOpen;
            renderTable(currentTable);
          });
          const menu = document.createElement("div");
          menu.className = "sync-status-menu";
          menu.setAttribute("role", "menu");
          menu.hidden = !syncStatusMenuOpen;
          const options = [{ label: "全部状态", value: "" }, ...availableStatuses.map(status => ({ label: status, value: status }))];
          for (const option of options) {
            const item = document.createElement("button");
            item.type = "button";
            item.setAttribute("role", "menuitemradio");
            item.setAttribute("aria-checked", String(activeSyncStatus === option.value));
            const check = document.createElement("span");
            check.className = "sync-status-menu-check";
            check.textContent = activeSyncStatus === option.value ? "✓" : "";
            const optionLabel = document.createElement("span");
            optionLabel.textContent = option.label;
            item.append(check, optionLabel);
            item.addEventListener("click", event => {
              event.stopPropagation();
              activeSyncStatus = option.value;
              syncStatusMenuOpen = false;
              tablePage = 1;
              renderTable(currentTable);
            });
            menu.appendChild(item);
          }
          label.append(text, toggle, menu);
          th.appendChild(label);
        } else {
          th.textContent = header;
        }
        th.style.width = `${columnWeight(header, table.headers)}%`;
        headerRow.appendChild(th);
      }
      const actionsHeader = document.createElement("th");
      actionsHeader.textContent = "操作";
      actionsHeader.style.width = `${columnWeight("操作", table.headers)}%`;
      headerRow.appendChild(actionsHeader);
      tableHead.appendChild(headerRow);

      if (!table.rows.length) {
        const row = document.createElement("tr");
        const cell = document.createElement("td");
        cell.className = "empty";
        cell.colSpan = Math.max(table.headers.length + 1, 1);
        cell.textContent = activeSyncStatus ? "没有符合此同步状态的记录" : "暂无投递行";
        row.appendChild(cell);
        tableBody.appendChild(row);
        return;
      }

      visibleRows.forEach((values, pageIndex) => {
        const originalIndex = table.rowIndexes[start + pageIndex];
        const rowKey = rowIdentity(table.headers, values, originalIndex);
        const match = findMatch(table.headers, values);
        const row = document.createElement("tr");
        if (expandedKey === rowKey) row.classList.add("is-selected");

        values.forEach((value, valueIndex) => {
          const td = document.createElement("td");
          if (table.headers[valueIndex] === "公司") {
            td.appendChild(renderCompanyCell(value, originalIndex));
          } else if (table.headers[valueIndex] === "岗位") {
            td.appendChild(renderJobCell(value, rowKey, match));
          } else if (table.headers[valueIndex] === "同步状态") {
            td.appendChild(renderSiteState(value, table.lastQueries?.[start + pageIndex] || ""));
          } else {
            td.textContent = value;
            if (value) td.title = value;
          }
          row.appendChild(td);
        });
        const actionsCell = document.createElement("td");
        actionsCell.appendChild(renderRowActions(
          table.site_urls?.[originalIndex] || "",
          table.company_keys?.[originalIndex] || "",
          valueByHeader(table.headers, values, "同步状态"),
          table.query_enabled?.[originalIndex] === true,
          table.row_uuids?.[originalIndex] || ""
        ));
        row.appendChild(actionsCell);
        tableBody.appendChild(row);

        if (expandedKey === rowKey) {
          tableBody.appendChild(renderJdRow(table.headers.length + 1, match));
        }
      });
    }

    function columnWeight(header, headers) {
      const weights = {
        "公司": 1.1,
        "岗位": 1.7,
        "城市": 0.9,
        "投递阶段": 1.1,
        "投递日期": 0.9,
        "官网进度": 1.1,
        "同步状态": 2,
        "最近同步时间": 1.4,
        "操作": 1.25,
      };
      const total = [...headers, "操作"]
        .reduce((sum, name) => sum + (weights[name] || 1), 0);
      return ((weights[header] || 1) / Math.max(total, 1)) * 100;
    }

    function renderRowActions(siteUrl, companyKey, syncState, queryEnabled, recordUuid) {
      const actions = document.createElement("div");
      actions.className = "row-actions";
      if (syncState === "可查询" && queryEnabled && recordUuid) {
        const query = document.createElement("button");
        query.type = "button";
        query.textContent = "查状态";
        query.title = "只查询并更新这条投递记录";
        query.addEventListener("click", () => queryRecordStatus(recordUuid, query));
        actions.appendChild(query);
      } else if (siteUrl) {
        const login = document.createElement("button");
        login.type = "button";
        login.textContent = "登录并更新";
        login.title = "在 Chrome 中打开官网；登录并浏览投递记录时自动采集并尝试更新";
        login.addEventListener("click", () => startLoginCapture(siteUrl, companyKey, login));
        actions.appendChild(login);
      }
      if (recordUuid) {
        const remove = document.createElement("button");
        remove.type = "button";
        remove.className = "delete-record";
        remove.textContent = "删除";
        remove.title = "删除这条当前投递记录";
        remove.setAttribute("aria-label", "删除投递记录");
        remove.addEventListener("click", () => deleteRecord(recordUuid, remove));
        actions.appendChild(remove);
      }
      return actions;
    }

    async function deleteRecord(recordUuid, buttonEl) {
      const rowIndex = currentTable?.row_uuids?.indexOf(recordUuid) ?? -1;
      const row = rowIndex >= 0 ? currentTable.rows[rowIndex] : [];
      const company = valueByHeader(currentTable.headers, row, "公司") || "该公司";
      if (!window.confirm(`确定删除${company}的当前投递记录吗？`)) return;
      buttonEl.disabled = true;
      try {
        const response = await fetch("/api/table/delete", {
          method: "POST", headers: { "content-type": "application/json" },
          body: JSON.stringify({ record_uuid: recordUuid }),
        });
        const result = await response.json();
        if (!result.ok) throw new Error(result.error || "删除失败");
        jdMatches = result.jd_matches.matches || [];
        currentTable = result.table;
        tablePage = Math.min(tablePage, Math.max(1, Math.ceil(currentTable.rows.length / TABLE_PAGE_SIZE)));
        renderTable(currentTable);
        renderOpportunities();
        setStatus(`${company}的记录已删除。`, "已删除", "is-success");
      } catch (error) {
        buttonEl.disabled = false;
        setStatus(error.message || "删除失败", "失败", "is-error");
      }
    }

    async function queryRecordStatus(recordUuid, buttonEl) {
      buttonEl.disabled = true;
      buttonEl.textContent = "查询中…";
      try {
        const response = await fetch("/api/table/query", {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ record_uuid: recordUuid }),
        });
        const result = await response.json();
        if (!result.ok) throw new Error(result.error || "查询失败");
        jdMatches = result.jd_matches.matches || [];
        currentTable = result.table;
        renderTable(currentTable);
        renderOpportunities();
        const updated = Number(result.summary?.rows_updated || 0);
        const queriedIndex = result.table.row_uuids?.indexOf(recordUuid) ?? -1;
        const statusIndex = result.table.headers?.indexOf("同步状态") ?? -1;
        const queryState = queriedIndex >= 0 && statusIndex >= 0
          ? result.table.rows?.[queriedIndex]?.[statusIndex]
          : "";
        if (queryState === "查询失败") {
          setStatus("当前查询失败，进度保持原值。请查看本地诊断日志确认原因。", "查询失败", "is-error");
          return;
        }
        setStatus(
          updated ? `查询完成，已更新 ${updated} 条记录。` : "查询完成，没有发现可更新的投递记录。",
          updated ? "已更新" : "查询完成",
          "is-success"
        );
      } catch (error) {
        buttonEl.disabled = false;
        buttonEl.textContent = "查状态";
        setStatus(error.message || "查询失败", "失败", "is-error");
      }
    }

    function startLoginCapture(siteUrl, companyKey, buttonEl) {
      let parsedUrl;
      try { parsedUrl = new URL(siteUrl); } catch { return; }
      if (parsedUrl.protocol !== "https:") {
        setStatus("该记录没有可安全打开的招聘官网地址。", "无法打开", "is-error");
        return;
      }
      if (document.documentElement.dataset.jatCaptureExtension !== "connected") {
        window.open(parsedUrl.href, "_blank", "noopener,noreferrer");
        setStatus("已打开官网；未检测到 Chrome 扩展，本次不会自动采集或更新。", "仅打开官网", "is-error");
        return;
      }

      const requestId = crypto.randomUUID();
      buttonEl.disabled = true;
      buttonEl.textContent = "正在打开…";
      const timeout = window.setTimeout(() => {
        buttonEl.disabled = false;
        buttonEl.textContent = "登录并更新";
        setStatus("扩展没有响应。请确认已启用 Tracker Chrome 扩展后重试。", "未启动", "is-error");
      }, 8000);
      const onResult = event => {
        if (event.source !== window || event.origin !== window.location.origin) return;
        const result = event.data;
        if (result?.source !== "job-application-tracker-capture-extension"
          || result.type !== "jat:open-site-and-capture-result"
          || result.requestId !== requestId) return;
        window.clearTimeout(timeout);
        window.removeEventListener("message", onResult);
        buttonEl.disabled = false;
        buttonEl.textContent = "登录并更新";
        if (result.ok) {
          if (result.captureReady === false) {
            setStatus("官网已打开，但扩展捕获脚本未启动；可先登录，随后用插件手动捕获。", "仅打开官网", "is-error");
          } else {
            setStatus("已在 Chrome 打开官网并开始自动采集；请登录后进入投递记录页。", "采集中", "is-success");
          }
        } else {
          setStatus(`未能启动自动采集：${result.error || "请确认扩展和本地助手已启动"}`, "未启动", "is-error");
        }
      };
      window.addEventListener("message", onResult);
      window.postMessage({
        source: "job-application-tracker-dashboard",
        type: "jat:open-site-and-capture",
        requestId,
        siteUrl: parsedUrl.href,
        company: companyKey,
      }, window.location.origin);
    }

    window.addEventListener("message", event => {
      if (event.source !== window || event.origin !== window.location.origin) return;
      const result = event.data;
      if (result?.source !== "job-application-tracker-capture-extension"
        || result.type !== "jat:auto-capture-finished") return;
      if (result.uploaded) {
        loadProgressTable().then(() => setStatus(
          result.message || "官网信息已采集并提交更新。",
          result.ok ? "已更新" : "需查看详情",
          result.ok ? "is-success" : "is-error"
        )).catch(() => setStatus("信息已提交；读取投递表失败，请稍后刷新。", "已提交", "is-error"));
      } else if (!result.ok) {
        setStatus(result.message || "自动采集暂时无法提交，请确认本地助手是否运行。", "提交失败", "is-error");
      } else {
        setStatus(result.message || "已采集官网信息，正在尝试更新投递进度。", "采集中", "");
      }
    });

    function renderSiteState(value, lastQuery) {
      const wrap = document.createElement("div");
      wrap.className = "site-state";
      const label = document.createElement("span");
      label.className = "site-state-label";
      if (value === "可查询") label.classList.add("is-queryable");
      if (value === "查询失败") label.classList.add("is-failed");
      label.textContent = value || "未接入";
      wrap.appendChild(label);
      if (lastQuery) {
        const detail = document.createElement("span");
        detail.className = "site-state-detail";
        detail.textContent = `更新于 ${lastQuery}`;
        wrap.appendChild(detail);
      }
      return wrap;
    }

    function renderTablePagination(total, totalPages) {
      const currentPage = Math.min(tablePage, Math.max(totalPages, 1));
      tablePagination.hidden = total === 0;
      tablePageNumbers.replaceChildren();
      for (const item of tablePageItems(currentPage, totalPages)) {
        if (item === "…") {
          const ellipsis = document.createElement("span");
          ellipsis.className = "table-page-ellipsis";
          ellipsis.textContent = item;
          ellipsis.setAttribute("aria-hidden", "true");
          tablePageNumbers.appendChild(ellipsis);
          continue;
        }
        const pageButton = document.createElement("button");
        pageButton.className = "table-page-number";
        pageButton.type = "button";
        pageButton.textContent = String(item);
        pageButton.dataset.page = String(item);
        if (item === currentPage) pageButton.setAttribute("aria-current", "page");
        pageButton.setAttribute("aria-label", `第 ${item} 页`);
        tablePageNumbers.appendChild(pageButton);
      }
      tablePrevPage.disabled = tablePage <= 1;
      tableNextPage.disabled = tablePage >= totalPages;
    }

    function tablePageItems(currentPage, totalPages) {
      if (totalPages <= 7) return Array.from({ length: totalPages }, (_, index) => index + 1);
      const pages = new Set([1, totalPages, currentPage, currentPage - 1, currentPage + 1]);
      const result = [];
      let previous = 0;
      for (const page of [...pages].filter(page => page >= 1 && page <= totalPages).sort((a, b) => a - b)) {
        if (previous && page - previous > 1) result.push("…");
        result.push(page);
        previous = page;
      }
      return result;
    }

    function renderCompanyCell(value, rowIndex) {
      const input = document.createElement("input");
      input.className = "company-input";
      input.type = "text";
      input.value = value;
      input.title = "点击修改公司显示名称";
      input.setAttribute("aria-label", "公司");
      input.addEventListener("keydown", event => {
        if (event.key === "Enter") {
          event.preventDefault();
          input.blur();
        }
        if (event.key === "Escape") {
          input.value = value;
          input.blur();
        }
      });
      input.addEventListener("blur", () => {
        const next = input.value.trim();
        if (!next || next === value) {
          input.value = value;
          return;
        }
        updateCompanyLabel(rowIndex, next, input);
      });
      return input;
    }

    async function updateCompanyLabel(rowIndex, companyLabel, input) {
      input.disabled = true;
      try {
        const response = await fetch("/api/table/company", {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ row_index: rowIndex, company_label: companyLabel }),
        });
        const result = await response.json();
        if (!result.ok) throw new Error(result.error || "保存失败");
        jdMatches = result.jd_matches.matches || [];
        currentTable = result.table;
        renderTable(currentTable);
        renderOpportunities();
        setStatus("已保存", "已保存", "is-success");
      } catch (error) {
        input.disabled = false;
        setStatus(error.message, "失败", "is-error");
      }
    }

    function renderJobCell(value, rowKey, match) {
      const wrap = document.createElement("div");
      wrap.className = "job-cell";
      const title = document.createElement("span");
      title.className = "job-title";
      title.textContent = value;
      title.title = value;

      const toggle = document.createElement("button");
      toggle.className = "jd-toggle";
      if (match) toggle.classList.add("has-match");
      toggle.type = "button";
      const isExpanded = expandedKey === rowKey;
      toggle.textContent = isExpanded ? "▾" : "▸";
      toggle.setAttribute("aria-expanded", String(isExpanded));
      toggle.title = isExpanded ? "收起 JD" : match ? "展开 JD" : "展开 JD 状态";
      toggle.setAttribute("aria-label", isExpanded ? "收起 JD" : "展开 JD");
      toggle.addEventListener("click", () => {
        expandedKey = expandedKey === rowKey ? "" : rowKey;
        renderTable(currentTable);
      });
      wrap.appendChild(toggle);
      wrap.appendChild(title);
      return wrap;
    }

    function renderJdRow(colSpan, match) {
      const row = document.createElement("tr");
      const cell = document.createElement("td");
      cell.className = "jd-panel-cell";
      cell.colSpan = colSpan;
      cell.appendChild(renderJdPanel(match));
      row.appendChild(cell);
      return row;
    }

    function renderJdPanel(match) {
      const panel = document.createElement("section");
      panel.className = "jd-panel";

      if (!match) {
        const empty = document.createElement("p");
        empty.className = "jd-text";
        empty.textContent = jdMatches.length
          ? "暂无该岗位的 JD 匹配结果。"
          : "暂无 JD 匹配数据。运行 collect-jds 生成匹配结果。";
        panel.appendChild(empty);
        return panel;
      }

      if (match.status === "not_found" || match.status === "error" || match.status === "matched_application_only") {
        const status = document.createElement("p");
        status.className = "jd-text";
        status.textContent = match.status === "matched_application_only"
          ? "已找到投递岗位，但还没有 JD 正文。"
          : match.status === "error"
            ? "JD 获取失败，请重新运行 collect-jds。"
            : "没有找到匹配的 JD。";
        panel.appendChild(status);
        if (match.candidates?.length) {
          const candidate = match.candidates[0];
          if (candidate.title) appendSection(panel, "相近岗位", candidate.title);
        }
        return panel;
      }

      if (match.status === "ambiguous") {
        const status = document.createElement("p");
        status.className = "jd-text";
        status.textContent = "找到多个相近岗位，暂时无法确认匹配结果。";
        panel.appendChild(status);
        return panel;
      }

      const header = document.createElement("div");
      header.className = "jd-panel-header";
      const titleWrap = document.createElement("div");
      const title = document.createElement("h2");
      title.className = "jd-title";
      title.textContent = match.matched_title || match.applied_title || "未命名岗位";
      titleWrap.appendChild(title);
      titleWrap.appendChild(renderMeta(match));
      header.appendChild(titleWrap);
      if (match.job_url) {
        const link = document.createElement("a");
        link.className = "jd-link";
        link.href = match.job_url;
        link.target = "_blank";
        link.rel = "noreferrer";
        link.textContent = "打开官网";
        header.appendChild(link);
      }
      panel.appendChild(header);

      const grid = document.createElement("div");
      grid.className = "jd-grid";
      appendSection(grid, "职责", match.responsibilities || match.description);
      appendSection(grid, "要求", match.requirements);
      if (match.bonus) appendSection(grid, "加分项", match.bonus);
      panel.appendChild(grid);

      return panel;
    }

    function renderMeta(match) {
      const meta = document.createElement("div");
      meta.className = "jd-meta";
      const items = [
        match.project || "",
        match.location || "",
        match.department || "",
      ].filter(Boolean);
      for (const item of items) {
        const span = document.createElement("span");
        span.textContent = item;
        meta.appendChild(span);
      }
      return meta;
    }

    function appendSection(parent, headingText, bodyText) {
      if (!bodyText) return;
      const section = document.createElement("div");
      section.className = "jd-section";
      const heading = document.createElement("h3");
      heading.textContent = headingText;
      const body = document.createElement("p");
      body.className = "jd-text";
      body.textContent = bodyText;
      section.appendChild(heading);
      section.appendChild(body);
      parent.appendChild(section);
    }

    function findMatch(headers, values) {
      const company = valueByHeader(headers, values, "公司");
      const title = valueByHeader(headers, values, "岗位");
      const key = normalize(`${company}|${title}`);
      return jdMatches.find(match => normalize(`${match.company_label || match.company}|${match.applied_title}`) === key)
        || jdMatches.find(match => normalize(`${match.company_label || match.company}|${match.matched_title || ""}`) === key);
    }

    function valueByHeader(headers, values, name) {
      const index = headers.indexOf(name);
      return index >= 0 ? values[index] || "" : "";
    }

    function visibleTable(table) {
      const headers = table.headers || [];
      const combinesSiteState = headers.includes("同步状态") && headers.includes("上次查询");
      const lastQueryIndex = headers.indexOf("上次查询");
      const syncStatusIndex = headers.indexOf("同步状态");
      const sourceRows = table.rows || [];
      const rowIndexes = sourceRows
        .map((values, index) => ({ values, index }))
        .filter(({ values }) => !activeSyncStatus || syncStatusIndex < 0 || String(values[syncStatusIndex] || "未接入") === activeSyncStatus)
        .map(({ index }) => index);
      const visibleIndexes = headers
        .map((header, index) => ({ header: String(header || "").trim(), index }))
        .filter(item => !item.header.startsWith("__") && !(combinesSiteState && item.header === "上次查询"))
        .map(item => item.index);
      return {
        ...table,
        headers: visibleIndexes.map(index => String(headers[index] || "").trim()),
        rows: rowIndexes.map(rowIndex => visibleIndexes.map(index => sourceRows[rowIndex][index] || "")),
        rowIndexes,
        lastQueries: combinesSiteState ? rowIndexes.map(rowIndex => sourceRows[rowIndex][lastQueryIndex] || "") : [],
      };
    }

    function isCapturedOpportunity(item) {
      const company = normalize(item.company);
      if (!company || !currentTable.headers.length) return false;
      return currentTable.rows.some(values => normalize(valueByHeader(currentTable.headers, values, "公司")) === company);
    }

    function rowIdentity(headers, values, index) {
      return `${index}:${valueByHeader(headers, values, "公司")}:${valueByHeader(headers, values, "岗位")}`;
    }

    function normalize(value) {
      return String(value || "").toLowerCase().replace(/\\s+/g, "");
    }

    function setStatus(message, label, stateClass) {
      statusEl.textContent = message;
      statusPill.textContent = label;
      statusPill.className = "status-pill";
      if (stateClass) statusPill.classList.add(stateClass);
      statusBar.classList.add("is-visible");
      window.clearTimeout(statusTimer);
      statusRemaining = stateClass === "is-error" ? 7000 : 3600;
      scheduleStatusHide();
    }

    function scheduleStatusHide() {
      window.clearTimeout(statusTimer);
      if (statusPaused) return;
      statusHideDeadline = Date.now() + statusRemaining;
      statusTimer = window.setTimeout(() => statusBar.classList.remove("is-visible"), statusRemaining);
    }

    function pauseStatusHide() {
      if (statusPaused) return;
      statusPaused = true;
      statusRemaining = Math.max(0, statusHideDeadline - Date.now());
      window.clearTimeout(statusTimer);
    }

    function resumeStatusHide() {
      if (!statusPaused) return;
      statusPaused = false;
      scheduleStatusHide();
    }

    function refreshStatusPause() {
      if (statusHovering || statusFocused) pauseStatusHide();
      else resumeStatusHide();
    }

    statusBar.addEventListener("mouseenter", () => { statusHovering = true; refreshStatusPause(); });
    statusBar.addEventListener("mouseleave", () => { statusHovering = false; refreshStatusPause(); });
    statusBar.addEventListener("focusin", () => { statusFocused = true; refreshStatusPause(); });
    statusBar.addEventListener("focusout", event => {
      if (!statusBar.contains(event.relatedTarget)) {
        statusFocused = false;
        refreshStatusPause();
      }
    });
    button.addEventListener("click", syncNow);
    progressTab.addEventListener("click", () => showTab("progress"));
    opportunitiesTab.addEventListener("click", () => showTab("opportunities"));
    resumeTab.addEventListener("click", () => showTab("resume"));
    capturePreviewTab.addEventListener("click", () => showTab("capture-preview"));
    refreshCapturePreviewButton.addEventListener("click", loadCapturePreview);
    opportunitySearch.addEventListener("input", () => {
      opportunityPage = 1;
      renderOpportunities();
    });
    opportunityIndustry.addEventListener("change", () => { opportunityPage = 1; renderOpportunities(); });
    opportunityPrevPage.addEventListener("click", () => {
      opportunityPage = Math.max(1, opportunityPage - 1);
      renderOpportunities();
    });
    opportunityNextPage.addEventListener("click", () => {
      opportunityPage += 1;
      renderOpportunities();
    });
    tablePrevPage.addEventListener("click", () => {
      tablePage = Math.max(1, tablePage - 1);
      renderTable(currentTable);
    });
    document.addEventListener("click", event => {
      if (syncStatusMenuOpen && !event.target.closest(".sync-status-header")) {
        syncStatusMenuOpen = false;
        renderTable(currentTable);
      }
    });
    document.addEventListener("keydown", event => {
      if (syncStatusMenuOpen && event.key === "Escape") {
        syncStatusMenuOpen = false;
        renderTable(currentTable);
      }
    });
    tableNextPage.addEventListener("click", () => {
      tablePage += 1;
      renderTable(currentTable);
    });
    tablePageNumbers.addEventListener("click", event => {
      const pageButton = event.target.closest("button[data-page]");
      if (!pageButton) return;
      tablePage = Number(pageButton.dataset.page);
      renderTable(currentTable);
    });
    refreshCategoriesButton.addEventListener("click", refreshCategories);
    syncJobCatalogButton.addEventListener("click", syncJobCatalog);
    uploadResumeButton.addEventListener("click", () => {
      resumeFile.click();
    });
    generateAdviceButton.addEventListener("click", generateAdvice);
    deleteResumeButton.addEventListener("click", () => {
      uploadedResumeText = "";
      resumeFile.value = "";
      resumeFileName.textContent = "未选择文件";
      if (activeCategoryId) {
        delete adviceCache[activeCategoryId];
      }
      adviceOutput.replaceChildren();
      setStatus("已删除", "已删除", "is-success");
    });
    resumeFile.addEventListener("change", async () => {
      const file = resumeFile.files && resumeFile.files[0];
      if (!file) return;
      uploadedResumeText = await file.text();
      resumeFileName.textContent = file.name;
      setStatus("上传完成", "已读取", "is-success");
    });
    clearLegacyAdviceCache();
    loadDashboard().catch(error => {
      setStatus(error.message, "失败", "is-error");
    });
  </script>
</body>
</html>
"""
