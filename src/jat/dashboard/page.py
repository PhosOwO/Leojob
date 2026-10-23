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
    /* Keep the résumé strategy menu outside the panel's rounded clipping edge. */
    #resumePanel { overflow: visible; }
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
      flex-wrap: nowrap;
      gap: 12px;
      align-items: center;
      min-width: 0;
      overflow-x: auto;
      padding-bottom: 2px;
    }
    #opportunitySearch {
      flex: 1 0 280px;
      margin: 0;
      min-height: 38px;
      font-size: 14px;
    }
    #opportunityIndustry { flex: 0 0 240px; min-width:180px; max-width:100%; margin:0; white-space:nowrap; }
    #manageIndustryCategories { flex:0 0 auto; width:auto; min-height:38px; margin:0; padding:0 12px; white-space:nowrap; }
    .opportunity-summary { flex:0 0 auto; white-space:nowrap; }
    #opportunitiesPanel .panel-header p { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
    #industryMappingDialog { width:min(560px, calc(100vw - 28px)); max-height:85vh; padding:0; border:0; border-radius:10px; }
    #industryMappingDialog::backdrop { background:rgba(17, 31, 42, .38); }
    #industryMappingDialog article { margin:0; padding:18px; }
    #industryMappingDialog header { display:flex; align-items:center; justify-content:space-between; gap:12px; }
    #industryMappingDialog h3 { margin:0; font-size:17px; }
    #industryMappingDialog p { margin:8px 0 14px; color:var(--muted-text); font-size:13px; white-space:nowrap; overflow-x:auto; }
    #industryMappingRows { display:grid; gap:8px; max-height:55vh; overflow:auto; }
    .industry-mapping-row { display:grid; grid-template-columns:minmax(0, 1fr) 24px minmax(0, 1fr); align-items:center; gap:8px; }
    .industry-mapping-row span { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
    .industry-mapping-row input { min-width:0; margin:0; min-height:34px; padding:5px 8px; font-size:13px; }
    #saveIndustryMappings { width:auto; margin:14px 0 0 auto; }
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
    .job-catalog-table .job-mark-actions { display:flex; flex-wrap:nowrap; align-items:center; gap:4px; white-space:nowrap; }
    .job-catalog-table button { width:auto; min-height:30px; margin:0; padding:3px 8px; font-size:12px; }
    .job-catalog-table .job-apply-controls { display:flex; flex-wrap:nowrap; align-items:center; gap:6px; min-height:30px; white-space:nowrap; }
    .job-catalog-table .job-apply-controls select,
    .job-catalog-table .job-apply-controls button { box-sizing:border-box; height:30px; min-height:30px; margin:0; align-self:center; line-height:1.2; vertical-align:middle; }
    .job-catalog-table .job-apply-controls select { width:150px; min-width:120px; max-width:150px; padding:3px 24px 3px 8px; font-size:12px; }
    .job-catalog-table .job-apply-role { display:block; box-sizing:border-box; flex:0 0 150px; width:150px; max-width:150px; overflow:hidden; color:var(--muted-text); font-size:12px; line-height:30px; text-overflow:ellipsis; white-space:nowrap; }
    .job-catalog-table .job-apply-button { flex:0 0 auto; white-space:nowrap; padding:3px 8px; font-size:12px; }
    .job-catalog-table .job-apply-hint { display:block; max-width:210px; overflow:hidden; color:var(--muted-text); font-size:11px; line-height:1.3; text-overflow:ellipsis; white-space:nowrap; }
    .job-catalog-table .job-apply-hint[hidden] { display:none; }
    .job-catalog-table .is-active { background:#e7f6ee; color:#116a3d; }
    .job-catalog-table .is-applied { border-color:#bfe4ce; background:#e7f6ee; color:#116a3d; }
    .job-catalog-table .is-applied:disabled { opacity:1; cursor:default; }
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
      grid-template-columns: minmax(0, 1fr);
      gap: 12px;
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
    .resume-sidebar { display: grid; grid-template-columns: auto minmax(0, 1fr); grid-template-rows: auto auto; column-gap: 12px; row-gap: 2px; align-items: center; min-width: 0; }
    .resume-sidebar .resume-actions { grid-column: 1; grid-row: 1; margin: 0; }
    .resume-sidebar .category-list { grid-column: 2; grid-row: 1; display: flex; align-items: flex-start; gap: 9px; min-width: 0; overflow-x: auto; padding: 1px 2px 7px; scrollbar-color: #c6d2da transparent; }
    .resume-sidebar .category-item { flex: 0 0 auto; min-height: 0; padding: 9px 13px; }
    .resume-sidebar .category-item h3 { margin: 0; font-size: 14px; }
    .active-category-summary { grid-column: 2; grid-row: 2; margin: 0 2px 3px; color: var(--muted-text); font-size: 12px; line-height: 1.4; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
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
    .resume-toolbar button { min-height: 34px; padding: 0 13px; border-radius: 6px; font-size: 13px; }
    #generateAdviceButton { border-color: #176e91; background: #176e91; }
    #deleteResumeButton { min-height: 34px; }
    .resume-body { display: block; padding: 10px 14px 14px; }
    .resume-file-panel { display: block; padding: 8px 10px; margin: 0 0 10px; }
    .resume-toolbar-row { display: flex; flex-wrap: nowrap; align-items: center; gap: 8px; min-width: 0; min-height: 36px; }
    .resume-control-group { display: inline-flex; align-items: center; gap: 7px; min-width: 0; white-space: nowrap; }
    .resume-control-label { margin: 0; color: #60727d; font-size: 12px; font-weight: 600; }
    .resume-toolbar-row .resume-toolbar { display: contents; }
    .resume-toolbar-row button,
    .resume-toolbar-row select,
    .analysis-mode-toggle { box-sizing: border-box; height: 36px !important; min-height: 36px !important; margin: 0 !important; }
    .resume-toolbar-row button { display: inline-flex; flex: 0 0 auto; align-items: center; justify-content: center; padding: 0 10px; font-size: 12px; line-height: 1; }
    .resume-category-select { width: 150px; padding: 0 28px 0 9px; font-size: 12px; }
    .resume-thinking-mode { width: 108px; padding: 0 24px 0 8px; font-size: 12px; }
    .resume-file-name { display: block; max-width: 170px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 12px; }
    #refreshCategoriesButton { width: 30px; min-width: 30px; padding: 0; border-color: #d9e3e8; background: #fff; color: #526672; font-size: 15px; }
    .analysis-mode-control { position: relative; flex: 0 0 auto; }
    .analysis-mode-toggle { display: inline-flex; align-items: center; justify-content: center; gap: 8px; padding: 0 10px; border: 1px solid #dbe4e9; border-radius: 6px; color: #526672; background: #fff; font-size: 12px; line-height: 1; white-space: nowrap; cursor: pointer; }
    .analysis-mode-toggle::after { content: ""; width: 7px; height: 7px; border-right: 1.5px solid #8797a1; border-bottom: 1.5px solid #8797a1; transform: translateY(-2px) rotate(45deg); }
    .analysis-mode-toggle[aria-expanded="true"]::after { transform: translateY(2px) rotate(225deg); }
    .analysis-mode-popover { position: absolute; z-index: 20; top: calc(100% + 6px); left: 0; right: auto; display: grid; grid-auto-rows: min-content; align-content: start; gap: 2px; width: min(320px, calc(100vw - 24px)); height: auto !important; min-height: 0 !important; padding: 7px 10px 10px; border: 1px solid #dbe4e9; border-radius: 8px; background: #fff; box-shadow: 0 8px 20px rgba(27,39,51,.12); white-space: normal; }
    .analysis-mode-popover[hidden] { display: none; }
    .analysis-mode-popover .skill-controls { display: grid; gap: 6px; }
    .analysis-mode-popover .skill-controls label { display: grid; gap: 5px; white-space: normal; }
    .analysis-mode-popover .skill-controls label[hidden],
    .analysis-mode-popover [hidden] { display: none !important; }
    .analysis-mode-popover .skill-controls select[multiple] { width: 100%; min-height: 72px; }
    .analysis-mode-popover .skill-manager { grid-column: auto; margin: 0; padding: 5px 0 0; }
    .analysis-mode-popover .skill-manager[open] > summary { margin: 0 0 3px; }
    .analysis-mode-popover .skill-manager > button { width: auto; min-height: 32px; margin: 0 !important; padding: 0 11px; line-height: 1.2; }
    .analysis-mode-popover .skill-list:empty { display: none; margin: 0; }
    .analysis-mode-popover #resumeSkillHelp[hidden] { display: none !important; margin: 0; }
    .resume-export-control { position: relative; flex: 0 0 auto; }
    .resume-export-toggle { gap: 7px; }
    .resume-export-toggle::after { content: ""; width: 6px; height: 6px; border-right: 1.5px solid currentColor; border-bottom: 1.5px solid currentColor; transform: translateY(-2px) rotate(45deg); }
    .resume-export-toggle[aria-expanded="true"]::after { transform: translateY(2px) rotate(225deg); }
    .resume-export-menu { position: absolute; z-index: 24; top: calc(100% + 6px); left: 0; display: grid; gap: 2px; width: 178px; padding: 6px; border: 1px solid #dbe4e9; border-radius: 8px; background: #fff; box-shadow: 0 8px 20px rgba(27,39,51,.12); }
    .resume-export-menu[hidden] { display: none; }
    .resume-export-menu button { width: 100%; justify-content: flex-start; border-color: transparent; background: #fff; color: #314550; }
    .resume-export-menu button:hover,
    .resume-export-menu button:focus { border-color: #d8e8ee; background: #f2f8fa; }
    .resume-file-panel > .resume-toolbar { grid-column: auto; grid-row: auto; }
    .resume-file-panel {
      display: grid;
      grid-template-columns: minmax(0, 1fr) auto;
      align-items: center;
      gap: 9px 14px;
      padding: 11px 13px;
      margin-bottom: 11px;
      border: 1px solid #e1e8ef;
      border-radius: var(--pico-border-radius);
      background: #fff;
    }
    .resume-file-name {
      margin: 0;
      color: var(--muted-text);
      font-size: 13px;
    }
    .resume-file-panel > .resume-file-name { grid-column: 1; }
    .resume-file-panel > .resume-toolbar { grid-column: 2; grid-row: 1; }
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
    .resume-review-workspace { display: grid; grid-template-columns: minmax(0, 1fr) minmax(280px, 340px); gap: 20px; align-items: start; }
    .resume-review-document { display: grid; gap: 0; height: min(68vh, 820px); min-height: 360px; overflow-y: auto; overscroll-behavior: contain; padding: 22px 28px; border: 1px solid #e3e9ed; border-radius: 10px; background: #fff; box-shadow: 0 2px 8px rgba(27,39,51,.035), 0 10px 24px rgba(27,39,51,.025); scrollbar-color: #c6d2da transparent; }
    .resume-review-section { position: relative; padding: 18px 0 20px; border: 0; border-radius: 0; background: transparent; box-shadow: none; scroll-margin-top: 90px; transition: background .18s, box-shadow .18s; }
    .resume-review-section:first-child { padding-top: 0; }
    .resume-review-section:last-child { border-bottom: 0; }
    .resume-review-section.is-active { background: #f5fbfd; box-shadow: 14px 0 #f5fbfd, -14px 0 #f5fbfd; }
    .resume-review-section h3 { margin: 0 0 5px; color: #243746; font-size: 16px; line-height: 1.45; letter-spacing: -.01em; }
    .resume-review-section .section-subtitle { margin: 0 0 8px; color: #7b8993; font-size: 12px; }
    .resume-section-content { color: #34434d; font-size: 14px; line-height: 1.78; overflow-wrap: anywhere; }
    .resume-section-content a { color: #176e91; text-decoration: underline; text-underline-offset: 2px; }
    .resume-section-content code { padding: 1px 4px; border-radius: 4px; background: #f1f4f6; font-size: .92em; }
    .resume-section-content p:first-child, .resume-section-content h4:first-child, .resume-section-content ul:first-child, .resume-section-content ol:first-child { margin-top: 0; }
    .resume-section-content p:last-child, .resume-section-content ul:last-child, .resume-section-content ol:last-child { margin-bottom: 0; }
    .resume-section-tools { display: flex; flex-wrap: wrap; gap: 7px; align-items: center; margin-top: 10px; }
    .resume-review-section .resume-section-tools button { width: auto; min-height: 27px; margin: 0; padding: 0 9px; border: 1px solid #dbe8ed; border-radius: 999px; background: #f4fafc; color: #236a80; font-size: 11px; }
    .resume-source-editor { display: grid; gap: 8px; margin: 0 0 12px; padding: 12px; border: 1px solid #dbe5e9; border-radius: 8px; background: #f9fbfc; }
    .resume-source-editor[hidden] { display: none; }
    .resume-source-editor textarea { width: 100%; min-height: 260px; margin: 0; padding: 12px; font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 13px; line-height: 1.65; white-space: pre; }
    .resume-source-editor-actions { display: flex; gap: 8px; }
    .resume-source-editor-actions button { width: auto; min-height: 32px; margin: 0; padding: 0 11px; font-size: 12px; }
    .quote-highlight { cursor: pointer; }
    .proposal-location-list { display: grid; gap: 5px; margin: 8px 0; }
    .proposal-location-list button { width: 100%; margin: 0; padding: 7px 9px; text-align: left; font-size: 12px; line-height: 1.45; }
    .proposal-card.is-selected { border-color: #80b8ca; background: #F1F8FC; box-shadow: 0 0 0 2px rgba(23,124,160,.10); }
    .proposal-history { margin-top: 4px; padding: 9px 11px; border: 1px solid #e4e9ec; border-radius: 8px; background: #fbfcfd; }
    .proposal-history summary { color: #667985; font-size: 12px; cursor: pointer; }
    .proposal-history .proposal-card { margin-top: 9px; }
    .resume-section-edit { display: grid; gap: 8px; }
    .resume-review-section textarea { display: block; width: 100%; min-height: 150px; margin: 0; padding: 10px 12px; border: 1px solid #d7e0e5; border-radius: 6px; background: #fff; color: #34434d; box-shadow: none; resize: vertical; font-family: inherit; font-size: 13px; line-height: 1.7; white-space: pre-wrap; }
    .resume-section-edit-actions { display: flex; gap: 8px; }
    .resume-review-workspace > .comment-list { position: sticky; top: 18px; display: grid; gap: 12px; min-width: 0; height: min(68vh, 820px); min-height: 360px; overflow-y: auto; overscroll-behavior: contain; padding: 1px 4px 1px 1px; scrollbar-color: #c6d2da transparent; }
    .review-summary { display: flex; align-items: center; gap: 14px; margin: 2px 0 18px; padding: 12px 16px; border: 1px solid #e5ebee; border-left: 3px solid #187ca0; border-radius: 8px; background: #fff; }
    .review-summary-copy { flex: 1; min-width: 0; }
    .review-summary .decision-pill { flex: 0 0 auto; margin: 0; }
    .review-summary h3 { margin: 0 0 7px; color: #34434d; font-size: 14px; font-weight: 500; line-height: 1.5; }
    .review-summary p { margin: 0; color: #445762; font-size: 13px; font-weight: 400; line-height: 1.55; }
    .review-summary-points { display: grid; gap: 3px; margin: 0; padding-left: 18px; color: #34434d; font-size: 13px; font-weight: 400; line-height: 1.5; }
    .proposal-card { padding: 16px 17px; border-color: #e4e9ec; border-radius: 9px; box-shadow: 0 3px 12px rgba(27,39,51,.035); }
    .proposal-empty-state { margin: 0; padding: 14px; border: 1px solid #e4e9ec; border-radius: 8px; color: #71808a; background: #fff; font-size: 13px; line-height: 1.6; }
    .proposal-card h3 { color: #2f414d; font-size: 15px; }
    .proposal-card.is-stale { border-color: #e2aaaa; background: #fffafa; }
    .proposal-card.is-accepted { border-color: #b5d7bd; background: #fbfefb; }
    .proposal-card pre { overflow-wrap: anywhere; white-space: pre-wrap; margin: 5px 0 0; padding: 9px 11px; border: 1px solid #edf0f2; border-radius: 6px; background: #f8fafb; color: #485862; font: inherit; font-size: 12px; line-height: 1.65; }
    .proposal-card .comment-section-label { margin-top: 13px; color: #71808a; letter-spacing: .02em; }
    .proposal-card .comment-actions { padding-top: 11px; border-top: 1px solid #edf0f2; }
    .proposal-card .comment-actions button { min-height: 31px; border-radius: 6px; }
    .proposal-card .comment-actions button:first-child:not(:disabled) { border-color: #176e91; background: #176e91; color: #fff; }
    .proposal-card .comment-actions button.proposal-undo-button { width: 30px; min-width: 30px; padding: 0; border: 1px solid #dbe4e9; background: #fff; color: #526672; font-size: 18px; line-height: 1; }
    .skill-manager { padding-top: 10px; border-top: 1px solid #eef1f3; }
    .skill-manager summary { color: #60727d; font-size: 12px; cursor: pointer; }
    .skill-manager[open] summary { margin-bottom: 10px; }
    .skill-controls { grid-column: 1 / -1; display: flex; gap: 10px; align-items: center; min-width: 0; }
    .skill-controls label { display: flex; align-items: center; gap: 9px; margin: 0; color: #697a84; font-size: 12px; white-space: nowrap; }
    .skill-controls select, .skill-controls button { min-height: 32px; margin: 0; font-size: 12px; }
    .skill-controls select[multiple] { width: min(380px, 46vw); min-height: 54px; padding: 4px 6px; }
    .skill-controls .skill-default-label { color: #71808a; font-size: 12px; }
    .skill-controls button { width: auto; padding: 0 12px; }
    .skill-manager { grid-column: 1 / -1; }
    .skill-manager > button { width: auto; min-height: 32px; margin: 0; padding: 0 11px; font-size: 12px; }
    .skill-list { display: grid; gap: 6px; margin: 10px 0; }
    .skill-item { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 8px 10px; border: 1px solid #e1e8ef; border-radius: 7px; background: #fff; font-size: 12px; }
    .skill-item button { width: auto; min-height: 28px; margin: 0; padding: 0 8px; font-size: 12px; }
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
    .local-report { display: grid; gap: 14px; }
    .local-report-score {
      display: flex; align-items: center; gap: 16px; padding: 14px 16px;
      border: 1px solid #e3e9ed; border-radius: 10px; background: #fff;
      box-shadow: 0 2px 8px rgba(27,39,51,.035);
    }
    .local-report-score-number {
      min-width: 64px; text-align: center; font-size: 34px; font-weight: 700; line-height: 1;
      color: #1f7a4d;
    }
    .local-report-score-number.is-warning { color: #b26a00; }
    .local-report-score-number.is-error { color: #c0392b; }
    .local-report-score-meta { display: grid; gap: 4px; min-width: 0; }
    .local-report-score-meta strong { font-size: 15px; color: #243746; }
    .local-report-score-meta small { color: #60727d; font-size: 12px; line-height: 1.5; }
    .local-report-categories { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 8px; }
    .local-report-category {
      display: grid; gap: 5px; padding: 9px 11px; border: 1px solid #e3e9ed;
      border-radius: 8px; background: #fff; font-size: 12px;
    }
    .local-report-category-head { display: flex; justify-content: space-between; color: #243746; font-weight: 600; }
    .local-report-category-head span:last-child { color: #60727d; font-weight: 700; }
    .local-report-category-bar { height: 5px; border-radius: 999px; background: #edf1f5; overflow: hidden; }
    .local-report-category-bar i { display: block; height: 100%; border-radius: 999px; background: #2f80ed; }
    .local-report-category-bar i.is-warning { background: #e67e22; }
    .local-report-category-bar i.is-error { background: #c0392b; }
    .local-report-category small { color: #7b8993; }
    .local-report-coverage { padding: 12px 14px; border: 1px solid #e3e9ed; border-radius: 8px; background: #fff; display: grid; gap: 9px; }
    .local-report-coverage h4 { margin: 0; font-size: 13px; color: #243746; }
    .local-report-coverage p { margin: 0; color: #60727d; font-size: 12px; line-height: 1.6; }
    .coverage-chips { display: flex; flex-wrap: wrap; gap: 6px; }
    .coverage-chip {
      display: inline-flex; align-items: center; padding: 2px 9px; border-radius: 999px;
      border: 1px solid #dbe8ed; background: #f4fafc; color: #236a80; font-size: 12px;
    }
    .coverage-chip.is-missing { border-color: #f3d6d0; background: #fdf3f1; color: #a04030; }
    .coverage-chip.is-stuffed { border-color: #f0e0c8; background: #fdf8ee; color: #946200; }
    .coverage-group-label { margin: 2px 0 0; color: #7b8993; font-size: 12px; font-weight: 600; }
    .local-report-finding { display: grid; gap: 4px; padding: 11px 13px; border: 1px solid #e5eaf0; border-radius: 8px; background: #fff; }
    .local-report-finding-head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
    .local-report-finding-head strong { font-size: 13.5px; color: #243746; }
    .local-report-finding p { margin: 0; color: #4a5b66; font-size: 12.5px; line-height: 1.65; }
    .severity-badge {
      display: inline-flex; padding: 1px 8px; border-radius: 999px; font-size: 11px; font-weight: 600;
      border: 1px solid transparent; white-space: nowrap;
    }
    .severity-badge.blocker { border-color: #f3cfc9; background: #fdf0ee; color: #b03a2e; }
    .severity-badge.warning { border-color: #f0e2c6; background: #fdf7ea; color: #9c6708; }
    .severity-badge.tip { border-color: #dbe8ed; background: #f2f8fb; color: #2c7a94; }
    .severity-badge.pass { border-color: #cde8d8; background: #f0faf4; color: #1e7a4d; }
    .streaming-placeholder { color: var(--muted-text); border-style: dashed; background: #f8fafb; }
    .is-streaming-preview { cursor: default !important; }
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
      background: #FFF8E8;
      border: 0 !important;
      border-radius: 2px;
      padding: 1px 2px;
      outline: 0 !important;
      box-shadow: none !important;
      color: #263746 !important;
      -webkit-text-fill-color: #263746;
      transition: background-color .15s ease;
    }
    .quote-highlight * { background-color: transparent !important; color: #263746 !important; -webkit-text-fill-color: #263746; }
    .quote-highlight:focus,
    .quote-highlight:focus-visible { border: 0 !important; outline: 0 !important; box-shadow: none !important; }
    .quote-highlight.is-selected { background: #F1F8FC; border: 0 !important; outline: 0 !important; box-shadow: none !important; }
    .quote-highlight.is-selected * { color: #1f2933 !important; -webkit-text-fill-color: #1f2933; }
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
    .history-toggle {
      width: auto;
      min-height: 28px;
      margin: 0;
      padding: 0 8px;
      border: 1px solid #d5e0e8;
      border-radius: 6px;
      background: #fff;
      color: #40535f;
      font-size: 13px;
      box-shadow: none;
    }
    .company-cell-wrap { display: flex; align-items: center; gap: 7px; min-width: 0; }
    .company-cell-wrap .company-input { flex: 1 1 auto; }
    .history-toggle:hover, .history-toggle[aria-expanded="true"] { border-color: #9bb8c5; color: #155e75; }
    .history-toggle:focus-visible { outline: 2px solid #3b82a0; outline-offset: 2px; }
    .application-history-cell { padding: 0 10px 12px !important; background: #fbfcfd; white-space: normal; }
    .application-history-panel { display: grid; gap: 6px; padding: 8px 0; border: 1px solid var(--panel-border); border-radius: 8px; background: #fff; }
    .application-history-heading { margin: 0; padding: 0 10px; color: var(--muted-text); font-size: 12px; font-weight: 700; }
    .application-history-list { display: grid; gap: 0; }
    .application-history-item { display: grid; grid-template-columns: 3fr 0.9fr 1.6fr 1.25fr; align-items: center; gap: 0; min-height: 42px; padding: 5px 10px; border-top: 1px solid #edf1f4; }
    .application-history-item:first-child { border-top: 0; }
    .application-history-item .job-title { max-width: 100%; }
    .application-history-progress { color: #40535f; font-size: 14px; }
    .application-history-spacer { display: none; }
    .application-history-jd { grid-column: 1 / -1; min-width: 0; padding-right: 10px; }
    .job-cell {
      display: flex;
      align-items: center;
      gap: 6px;
      min-width: 0;
      white-space: nowrap;
    }
    .job-cell-content { display:flex; align-items:center; flex:1 1 auto; flex-wrap:wrap; gap:4px 7px; min-width:0; white-space:normal; }
    .job-cell .job-title { flex:0 1 auto; max-width:none; overflow:visible; overflow-wrap:anywhere; text-overflow:clip; white-space:normal; }
    .job-date-tag { flex:0 0 auto; padding:2px 7px; border-radius:10px; background:#eef5f2; color:#426354; font-size:11px; line-height:1.5; white-space:nowrap; }
    .company-input {
      box-sizing: border-box;
      position: relative;
      top: 5px;
      display: block;
      width: 100%;
      min-width: 0;
      height: 32px;
      min-height: 32px;
      margin: 0;
      border: 1px solid transparent;
      border-radius: 6px;
      background: transparent;
      color: inherit;
      padding: 0 1px;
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
    .jd-upload {
      display: grid;
      gap: 9px;
      padding-top: 12px;
      border-top: 1px solid #e5ebef;
    }
    .jd-upload-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
    .jd-upload-actions button {
      width: auto;
      height: 34px;
      min-height: 34px;
      margin: 0;
      padding: 0 11px;
      border-radius: 6px;
      font-size: 13px;
      line-height: 1.2;
    }
    .jd-upload-editor { display: grid; gap: 8px; }
    .jd-upload-editor[hidden] { display: none; }
    .jd-upload-editor textarea { width: 100%; min-height: 180px; margin: 0; font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 13px; line-height: 1.55; }
    .jd-upload-hint,
    .jd-upload-status { margin: 0; color: #667985; font-size: 12px; line-height: 1.5; }
    .jd-upload-status:empty { display: none; }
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
        align-items:center;
      }
      .resume-body,
      .advice-grid,
      .annotation-workspace,
      .resume-review-workspace {
        grid-template-columns: 1fr;
      }
      .resume-toolbar-row { flex-wrap: wrap; gap: 6px; }
      .resume-control-group .resume-file-name { max-width: 120px; }
      .resume-review-document { height: min(62vh, 680px); min-height: 300px; padding: 24px; }
      .resume-review-workspace > .comment-list { position: static; height: min(62vh, 680px); min-height: 300px; }
      .review-summary { align-items: flex-start; flex-wrap: wrap; }
      .review-summary > button { margin-left: 0; }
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
      <button id="capturePreviewTab" class="view-tab" type="button" role="tab" aria-selected="false" aria-controls="capturePreviewPanel" hidden>抓包检查</button>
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
            <p>数据来源：腾讯文档岗位表；最近同步时间单独显示。收藏等标记保存在本机，已投状态来自个人投递记录。</p>
            <p id="jobCatalogSyncInfo">尚未同步</p>
          </div>
          <button id="syncJobCatalogButton" type="button">同步岗位表</button>
        </div>
        <div id="jobCatalogStats" class="industry-tabs job-catalog-stats" aria-label="岗位统计"></div>
        <div class="opportunity-body">
          <div class="opportunity-toolbar">
            <input id="opportunitySearch" type="search" placeholder="搜索公司、岗位、城市">
            <select id="opportunityIndustry" aria-label="按行业筛选"><option value="">全部行业</option></select>
            <button id="manageIndustryCategories" type="button">整理分类</button>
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
    <dialog id="industryMappingDialog" aria-labelledby="industryMappingTitle">
      <article>
        <header><h3 id="industryMappingTitle">整理行业分类</h3><button id="closeIndustryMapping" type="button" class="secondary" aria-label="关闭">×</button></header>
        <p>合并重复写法，或把某个分类改到统一名称。留空可恢复来源分类。</p>
        <div id="industryMappingRows"></div>
        <button id="saveIndustryMappings" type="button">保存分类</button>
      </article>
    </dialog>
    <section id="resumePanel" class="dashboard-panel tab-panel" aria-labelledby="resumeTab" role="tabpanel" hidden>
      <div class="panel-header">
        <div>
          <h2>简历分析</h2>
        </div>
      </div>
      <div class="resume-body">
        <section class="resume-main">
          <div class="resume-file-panel">
            <input id="resumeFile" type="file" accept=".txt,.md,.json,.doc,.docx,text/plain,text/markdown,application/json,application/msword,application/vnd.openxmlformats-officedocument.wordprocessingml.document">
            <div class="resume-toolbar-row">
              <div class="resume-control-group">
                <label for="resumeCategorySelect" class="resume-control-label">投递岗位</label>
                <select id="resumeCategorySelect" class="resume-category-select" aria-label="选择投递岗位"></select>
                <button id="refreshCategoriesButton" type="button" title="刷新岗位分类" aria-label="刷新岗位分类">↻</button>
              </div>
              <div class="resume-control-group">
                <span class="resume-control-label">简历</span>
                <span id="resumeFileName" class="resume-file-name" title="未选择简历">未选择简历</span>
                <button id="uploadResumeButton" type="button">上传</button>
              </div>
              <div class="resume-toolbar">
                <button id="editResumeMarkdownButton" type="button">编辑简历</button>
                <div class="resume-export-control">
                  <button id="exportResumeButton" class="resume-export-toggle" type="button" aria-haspopup="menu" aria-expanded="false" aria-controls="resumeExportMenu">导出</button>
                  <div id="resumeExportMenu" class="resume-export-menu" role="menu" hidden>
                    <button type="button" role="menuitem" data-export-format="doc">Word 97-2003（.doc）</button>
                    <button type="button" role="menuitem" data-export-format="docx">Word（.docx）</button>
                    <button type="button" role="menuitem" data-export-format="md">Markdown（.md）</button>
                    <button type="button" role="menuitem" data-export-format="pdf">PDF（.pdf）</button>
                    <button type="button" role="menuitem" data-export-format="json">JSON Resume（.json）</button>
                  </div>
                </div>
              </div>
              <div class="analysis-mode-control">
                <button id="analysisModeSummary" class="analysis-mode-toggle" type="button" aria-expanded="false" aria-controls="analysisModePopover">分析模式 · 默认策略</button>
                <div id="analysisModePopover" class="analysis-mode-popover" hidden>
                  <div class="skill-controls">
                    <label>自定义 Skill（可多选）<select id="resumeSkillSelect" multiple size="3" hidden></select></label>
                    <span id="resumeSkillDefault" class="skill-default-label">使用内置默认策略</span>
                  </div>
                  <details class="skill-manager">
                    <summary>管理自定义评审 Skill</summary>
                    <button id="importSkillButton" type="button" title="支持单个 Markdown 文件，不包含 references 目录。">导入 Markdown Skill</button>
                    <input id="skillFile" type="file" accept=".md,text/markdown,text/plain" hidden>
                    <p id="resumeSkillHelp" class="resume-file-name" hidden></p>
                    <div id="resumeSkillList" class="skill-list"></div>
                  </details>
                </div>
              </div>
              <select id="resumeThinkingMode" class="resume-thinking-mode" aria-label="模型思考模式" title="选择模型是否进行思考">
                <option value="thinking">思考模式</option>
                <option value="non_thinking">普通模式</option>
              </select>
              <button id="generateAdviceButton" type="button">简历分析</button>
              <button id="localChecksButton" type="button" title="本地体检：无需大模型，即时检查联系方式、时间段、段落与文风，并统计 JD 关键词覆盖">本地体检</button>
              <button id="cancelAdviceButton" type="button" hidden>取消分析</button>
              <button id="deleteResumeButton" type="button">重置</button>
            </div>
          </div>
          <div id="resumeSourceEditor" class="resume-source-editor" hidden>
            <label for="resumeSourceTextarea">简历可编辑内容</label>
            <textarea id="resumeSourceTextarea" spellcheck="false"></textarea>
            <div class="resume-source-editor-actions">
              <button id="saveResumeMarkdownButton" type="button">保存当前文本</button>
              <button id="cancelResumeMarkdownButton" type="button">取消</button>
            </div>
            <small>Word 内容会转换为可编辑文本；保存后可重新分析，并可导出为 DOC、DOCX、Markdown 或 PDF。</small>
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
    const manageIndustryCategories = document.querySelector("#manageIndustryCategories");
    const industryMappingDialog = document.querySelector("#industryMappingDialog");
    const industryMappingRows = document.querySelector("#industryMappingRows");
    const saveIndustryMappings = document.querySelector("#saveIndustryMappings");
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
    const resumeCategorySelect = document.querySelector("#resumeCategorySelect");
    const analysisModeSummary = document.querySelector("#analysisModeSummary");
    const analysisModePopover = document.querySelector("#analysisModePopover");
    const resumeFile = document.querySelector("#resumeFile");
    const resumeFileName = document.querySelector("#resumeFileName");
    const uploadResumeButton = document.querySelector("#uploadResumeButton");
    const generateAdviceButton = document.querySelector("#generateAdviceButton");
    const cancelAdviceButton = document.querySelector("#cancelAdviceButton");
    let activeResumeAnalysisController = null;
    const deleteResumeButton = document.querySelector("#deleteResumeButton");
    const editResumeMarkdownButton = document.querySelector("#editResumeMarkdownButton");
    const exportResumeButton = document.querySelector("#exportResumeButton");
    const resumeExportMenu = document.querySelector("#resumeExportMenu");
    const resumeSourceEditor = document.querySelector("#resumeSourceEditor");
    const resumeSourceTextarea = document.querySelector("#resumeSourceTextarea");
    const saveResumeMarkdownButton = document.querySelector("#saveResumeMarkdownButton");
    const cancelResumeMarkdownButton = document.querySelector("#cancelResumeMarkdownButton");
    const adviceOutput = document.querySelector("#adviceOutput");
    const localChecksButton = document.querySelector("#localChecksButton");
    const resumeSkillSelect = document.querySelector("#resumeSkillSelect");
    const resumeThinkingMode = document.querySelector("#resumeThinkingMode");
    try {
      const savedThinkingMode = localStorage.getItem("resumeThinkingMode");
      if (["thinking", "non_thinking"].includes(savedThinkingMode)) resumeThinkingMode.value = savedThinkingMode;
    } catch (_) {}
    const resumeSkillDefault = document.querySelector("#resumeSkillDefault");
    const importSkillButton = document.querySelector("#importSkillButton");
    const skillFile = document.querySelector("#skillFile");
    const resumeSkillList = document.querySelector("#resumeSkillList");
    const resumeSkillHelp = document.querySelector("#resumeSkillHelp");
    let jdMatches = [];
    let opportunities = [];
    let companyRows = [];
    let jdCategories = [];
    let activeCategoryId = "";
    let activeAnchorId = "";
    let activeCommentId = "";
    let uploadedResumeText = "";
    let currentResumeMarkdown = "";
    let originalResumeDocxBase64 = "";
    let originalResumeFormat = "md";
    let wordRewriteOperations = [];
    let currentResumeAnnotationMap = null;
    let resumeScrollSyncFrame = 0;
    let resumeScrollSyncTimer = null;
    let resumeScrollSyncPaused = false;
    let resumeScrollEndContainer = null;
    let resumeScrollEndHandler = null;
    let adviceCache = {};
    let currentResumeByAnchor = {};
    let resumeSkills = [];
    let resumeUndo = [];
    let activeIndustry = "待投";
    let activeDashboardTab = "progress";
    let lastSyncAt = "";
    let applicationEventCursor = 0;
    let applicationEvents = null;
    let catalogRefreshTimer = 0;
    let opportunityPage = 1;
    let tablePage = 1;
    let activeSyncStatus = "";
    let syncStatusMenuOpen = false;
    let currentTable = { headers: [], rows: [] };
    let expandedKey = "";
    let expandedHistoryKey = "";
    let statusTimer = 0;
    let statusHideDeadline = 0;
    let statusRemaining = 0;
    let statusPaused = false;
    let statusHovering = false;
    let statusFocused = false;

    function showTab(name) {
      activeDashboardTab = name;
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
      if (showingOpportunities) startApplicationEvents();
      else stopApplicationEvents();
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
        const result = await readJsonResponse(response, "岗位快照读取失败");
        if (!result.ok) throw new Error(result.error || "岗位快照读取失败");
        renderOpportunityState(result.catalog);
        applicationEventCursor = Number(result.event_cursor) || applicationEventCursor;
      } catch (error) {
        renderOpportunityError(error.message || "岗位快照读取失败");
      }
    }

    async function readJsonResponse(response, action) {
      const contentType = response.headers.get("content-type") || "";
      if (!contentType.toLowerCase().includes("application/json")) {
        throw new Error(`${action}：服务返回了非 JSON 响应（HTTP ${response.status}），请重启本地 Dashboard 后重试。`);
      }
      try {
        return await response.json();
      } catch {
        throw new Error(`${action}：服务响应格式无效（HTTP ${response.status}），请重启本地 Dashboard 后重试。`);
      }
    }

    async function fileToBase64(file) {
      const bytes = new Uint8Array(await file.arrayBuffer());
      let binary = "";
      const chunkSize = 32768;
      for (let offset = 0; offset < bytes.length; offset += chunkSize) {
        binary += String.fromCharCode(...bytes.subarray(offset, offset + chunkSize));
      }
      return btoa(binary);
    }

    function base64ToBlob(encoded, contentType) {
      const binary = atob(encoded);
      const bytes = new Uint8Array(binary.length);
      for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index);
      return new Blob([bytes], {type: contentType});
    }

    function downloadBlob(blob, filename) {
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    }

    async function startApplicationEvents() {
      if (applicationEvents || activeDashboardTab !== "opportunities" || document.hidden) return;
      await loadOpportunities();
      if (applicationEvents || activeDashboardTab !== "opportunities" || document.hidden) return;
      applicationEvents = new EventSource(`/api/job-catalog/events?after=${encodeURIComponent(applicationEventCursor)}`);
      applicationEvents.addEventListener("applications-changed", () => {
        if (catalogRefreshTimer) window.clearTimeout(catalogRefreshTimer);
        catalogRefreshTimer = window.setTimeout(() => {
          catalogRefreshTimer = 0;
          loadOpportunities();
        }, 120);
      });
    }

    function stopApplicationEvents() {
      if (applicationEvents) applicationEvents.close();
      applicationEvents = null;
      if (catalogRefreshTimer) window.clearTimeout(catalogRefreshTimer);
      catalogRefreshTimer = 0;
    }

    async function syncJobCatalog() {
      syncJobCatalogButton.disabled = true;
      try {
        setStatus("正在从腾讯文档读取岗位表……", "正在同步", "");
        const response = await fetch("/api/job-catalog/sync", {method:"POST",headers:{"content-type":"application/json"},body:"{}"});
        const result = await response.json();
        if (!response.ok || !result.ok) throw new Error(result.error || "同步失败");
        await loadOpportunities();
        setStatus(`同步完成：当前 ${companyRows.length} 家公司`, "同步成功", "is-success");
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
      const text = currentResumeMarkdown;
      if (!text) {
        setStatus("请先上传简历文件", "待上传", "is-warning");
        return;
      }
      generateAdviceButton.disabled = true;
      cancelAdviceButton.hidden = false;
      activeResumeAnalysisController = new AbortController();
      const requestStarted = performance.now();
      let firstCommentMs = null;
        const streamingPanel = createStreamingAdvicePanel(category?.label || "当前岗位");
        adviceOutput.replaceChildren(streamingPanel.root);
      setStatus("正在分析", "生成中", "");
      try {
        const response = await fetch("/api/resume/category-advice", {
          method: "POST",
          headers: { "Content-Type": "application/json", "Accept": "text/event-stream" },
          signal: activeResumeAnalysisController.signal,
          body: JSON.stringify({ category_id: categoryId, resume_text: text, skill_ids: Array.from(resumeSkillSelect.selectedOptions, option => option.value), thinking_mode: resumeThinkingMode.value }),
        });
        if (!response.ok || !response.body) throw new Error("无法启动简历分析流，请重试。");
        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";
        let result = null;
        while (true) {
          const { value, done } = await reader.read();
          buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
          let boundary;
          while ((boundary = buffer.indexOf("\\n\\n")) >= 0) {
            const frame = buffer.slice(0, boundary); buffer = buffer.slice(boundary + 2);
            const event = frame.match(/^event:\s*(.+)$/m)?.[1];
            const line = frame.match(/^data:\s*(.+)$/m)?.[1];
            if (!line) continue;
            const payload = JSON.parse(line);
            if (event === "comment") {
              if (firstCommentMs === null) firstCommentMs = Math.round(performance.now() - requestStarted);
              streamingPanel.comments.push(payload.comment || {});
              renderStreamingComments(streamingPanel);
              setStatus(`已生成 ${streamingPanel.comments.length} 条批注，正在继续分析`, "分析中", "");
            } else if (event === "complete") result = payload;
            else if (event === "error") throw new Error(payload.error || "简历分析失败，未获得完整结果。");
          }
          if (done) break;
        }
        if (!result) throw new Error("分析连接中断，结果不完整，请重新分析。");
        const fullRequestMs = Math.round(performance.now() - requestStarted);
        const firstValidCommentMs = firstCommentMs ?? (result.advice?.comments?.length ? fullRequestMs : null);
        console.info("resume_analysis_timing", { first_valid_comment_ms: firstValidCommentMs, full_request_ms: fullRequestMs });
        if (!result.ok) throw new Error(result.error || "建议生成失败");
        result.advice.category_id = categoryId;
        result.advice.category_label = category?.label || "";
        syncAdviceWithCurrentResume(result.advice);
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
        const message = error.name === "AbortError" ? "分析已取消，已收到的批注不构成完整结果。请重新分析以获取完整结果。" : error.message;
        if (activeCategoryId === categoryId) {
          adviceOutput.replaceChildren(renderAdviceEmpty(message));
        }
        setStatus(message, error.name === "AbortError" ? "已取消" : "失败", "is-error");
      } finally {
        activeResumeAnalysisController = null;
        cancelAdviceButton.hidden = true;
        generateAdviceButton.disabled = false;
      }
    }

    function createStreamingAdvicePanel(categoryLabel) {
      const root = document.createElement("div");
      const summary = document.createElement("article"); summary.className = "review-summary";
      const pill = document.createElement("span"); pill.className = "decision-pill revise"; pill.textContent = "正在分析";
      const copy = document.createElement("div"); copy.className = "review-summary-copy";
      const heading = document.createElement("h3"); heading.textContent = `${categoryLabel} · 正在生成简历批注`;
      const detail = document.createElement("p"); detail.textContent = "简历已就位，右侧批注会在完成校验后逐项出现。";
      copy.append(heading, detail); summary.append(pill, copy); root.appendChild(summary);
      const workspace = document.createElement("section"); workspace.className = "resume-review-workspace";
      const documentView = document.createElement("div"); documentView.className = "resume-review-document";
      const documentSection = document.createElement("article"); documentSection.className = "resume-review-section";
      documentSection.id = "resume-markdown-document";
      const content = renderResumeMarkdown(currentResumeMarkdown, [], null); content.classList.add("resume-section-content");
      documentSection.appendChild(content); documentView.appendChild(documentSection);
      const proposals = document.createElement("div"); proposals.className = "comment-list"; proposals.id = "resumeProposals"; proposals.setAttribute("aria-live", "polite");
      const placeholder = document.createElement("article"); placeholder.className = "comment-card streaming-placeholder";
      placeholder.textContent = "正在检查简历段落与岗位要求…"; proposals.appendChild(placeholder);
      workspace.append(documentView, proposals); root.appendChild(workspace);
      return { root, proposals, comments: [], advice: { comments: [] } };
    }

    function renderStreamingComments(panel) {
      panel.advice.comments = panel.comments;
      currentResumeAnnotationMap = buildResumeAnnotationMap(currentResumeMarkdown, panel.comments);
      panel.proposals.replaceChildren();
      panel.comments.forEach((comment, index) => {
        renderProposalCard(panel.advice, comment, panel.proposals, false, currentResumeAnnotationMap);
        const card = panel.proposals.lastElementChild;
        card.classList.add("is-streaming-preview");
        card.setAttribute("aria-disabled", "true");
        card.querySelectorAll("button").forEach(button => { button.disabled = true; });
        card.style.pointerEvents = "none";
      });
      const pending = document.createElement("article"); pending.className = "comment-card streaming-placeholder";
      pending.textContent = "继续生成其余批注…"; panel.proposals.appendChild(pending);
    }

    function renderCategories() {
      const previousId = activeCategoryId;
      resumeCategorySelect.replaceChildren();
      if (!jdCategories.length) {
        const option = new Option("无", "none");
        option.title = "没有可用的岗位 JD，将仅根据简历生成建议。";
        resumeCategorySelect.add(option);
        resumeCategorySelect.disabled = true;
        activeCategoryId = "none";
        renderCachedAdvice();
        return;
      }
      resumeCategorySelect.disabled = false;
      for (const category of jdCategories) {
        const option = new Option(category.label, category.id);
        option.title = category.summary || category.label;
        resumeCategorySelect.add(option);
      }
      activeCategoryId = jdCategories.some(item => item.id === previousId) ? previousId : jdCategories[0].id;
      resumeCategorySelect.value = activeCategoryId;
      renderCachedAdvice();
    }

    function updateAnalysisModeLabel() {
      const count = resumeSkillSelect.selectedOptions.length;
      analysisModeSummary.textContent = count ? `分析模式 · ${count} 个 Skill` : "分析模式 · 默认策略";
      resumeSkillDefault.hidden = count > 0;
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
      if (!advice) { adviceOutput.appendChild(renderAdviceEmpty("没有生成建议。")); return; }
      if (typeof advice.source_markdown === "string") currentResumeMarkdown = advice.source_markdown;
      const decision = advice.delivery_decision || {};
      const overview = document.createElement("article"); overview.className = "review-summary";
      const pill = document.createElement("span"); pill.className = `decision-pill ${decision.decision === "recommend_apply" ? "recommend" : "revise"}`; pill.textContent = decision.label || "建议修改"; overview.appendChild(pill);
      const copy = document.createElement("div"); copy.className = "review-summary-copy";
      const summaryText = advice.review_summary || cleanSuggestedName(advice.resume_version?.suggested_name || "简历评审");
      const summaryPoints = summaryText.split(/[。；;]+/).map(value => value.trim()).filter(Boolean);
      const summaryLine = advice.resume_version?.reason || decision.reason || advice.resume_version?.positioning || summaryPoints.shift() || "整体建议";
      const title = document.createElement("h3"); title.textContent = summaryLine; copy.appendChild(title);
      if (summaryPoints.length) {
        const points = document.createElement("ul"); points.className = "review-summary-points";
        summaryPoints.forEach(value => { const item = document.createElement("li"); item.textContent = value; points.appendChild(item); });
        copy.appendChild(points);
      }
      overview.appendChild(copy);
      adviceOutput.appendChild(overview);
      const workspace = document.createElement("section"); workspace.className = "resume-review-workspace";
      const documentView = document.createElement("div"); documentView.className = "resume-review-document";
      const documentSection = document.createElement("article"); documentSection.className = "resume-review-section"; documentSection.id = "resume-markdown-document";
      currentResumeAnnotationMap = buildResumeAnnotationMap(currentResumeMarkdown, advice.comments || []);
      const content = renderResumeMarkdown(currentResumeMarkdown, advice.comments || [], currentResumeAnnotationMap); content.classList.add("resume-section-content"); documentSection.appendChild(content);
      documentView.appendChild(documentSection);
      workspace.appendChild(documentView);
      const proposals = document.createElement("div"); proposals.className = "comment-list"; proposals.id = "resumeProposals";
      refreshProposalList(advice, proposals, currentResumeAnnotationMap); workspace.appendChild(proposals); adviceOutput.appendChild(workspace);
      documentView.addEventListener("scroll", () => {
        if (resumeScrollSyncPaused || resumeScrollSyncFrame) return;
        resumeScrollSyncFrame = requestAnimationFrame(() => {
          resumeScrollSyncFrame = 0;
          if (documentView.isConnected && !resumeScrollSyncPaused) syncActiveProposalFromDocument(documentView);
        });
      }, { passive: true });
    }

    function findOccurrences(text, quote) {
      if (!quote) return [];
      const result = []; let from = 0;
      while (from <= text.length - quote.length) { const at = text.indexOf(quote, from); if (at < 0) break; result.push(at); from = at + quote.length; }
      return result;
    }

    function proposalQuote(comment) {
      if (comment.status === "accepted" && comment.applied_text) return comment.applied_text;
      return comment.rewrite?.original || comment.target_quote || "";
    }

    function selectProposal(comment, occurrence = null, source = "proposal", scrollProposalCard = true) {
      activeAnchorId = comment.anchor_id;
      activeCommentId = comment.id;
      const entry = currentResumeAnnotationMap?.entries.get(comment.id);
      const hits = entry?.hits || [];
      if (occurrence !== null && hits[occurrence]) comment.selected_occurrence = occurrence;
      else if (hits.length === 1) comment.selected_occurrence = 0;
      else if (!hits[comment.selected_occurrence]) comment.selected_occurrence = undefined;
      document.querySelectorAll(".proposal-card").forEach(card => card.classList.toggle("is-selected", card.id === `proposal-${comment.id}`));
      document.querySelectorAll(".quote-highlight").forEach(mark => {
        const isSelected = mark.dataset.commentId === comment.id && Number(mark.dataset.occurrence) === comment.selected_occurrence;
        mark.classList.toggle("is-selected", isSelected);
      });
      refreshProposalSelectionControls(comment);
      const proposalList = document.querySelector("#resumeProposals");
      const proposalCard = document.getElementById(`proposal-${comment.id}`);
      if (source === "scroll") {
        // Advancing to a different annotation aligns its heading to the top of the pane.
        if (scrollProposalCard && proposalList && proposalCard) {
          const group = proposalCard.closest("details"); if (group) group.open = true;
          scrollWithin(proposalList, proposalCard.querySelector("h3"), "start");
        }
      } else if (source === "highlight") {
        // A deliberate click on a highlighted quote jumps to the proposal heading.
        if (proposalList && proposalCard) {
          const group = proposalCard.closest("details"); if (group) group.open = true;
          scrollWithin(proposalList, proposalCard.querySelector("h3"), "start");
        }
      } else if (Number.isInteger(comment.selected_occurrence)) {
        // A deliberate click on a proposal jumps back to its selected source quote.
        const documentScroller = document.querySelector(".resume-review-document");
        const mark = document.getElementById(`quote-${comment.id}-${comment.selected_occurrence}`);
        if (documentScroller && mark) {
          resumeScrollSyncPaused = true;
          clearTimeout(resumeScrollSyncTimer);
          if (resumeScrollEndContainer && resumeScrollEndHandler) resumeScrollEndContainer.removeEventListener("scrollend", resumeScrollEndHandler);
          const resumeSync = () => {
            clearTimeout(resumeScrollSyncTimer);
            if (resumeScrollEndContainer && resumeScrollEndHandler) resumeScrollEndContainer.removeEventListener("scrollend", resumeScrollEndHandler);
            resumeScrollEndContainer = null;
            resumeScrollEndHandler = null;
            resumeScrollSyncPaused = false;
            if (documentScroller.isConnected) syncActiveProposalFromDocument(documentScroller);
          };
          resumeScrollEndContainer = documentScroller;
          resumeScrollEndHandler = resumeSync;
          documentScroller.addEventListener("scrollend", resumeScrollEndHandler, { once: true });
          scrollWithin(documentScroller, mark, "start");
          resumeScrollSyncTimer = setTimeout(resumeSync, 900);
        }
      }
    }

    function refreshProposalSelectionControls(comment) {
      const card = document.getElementById(`proposal-${comment.id}`);
      if (!card) return;
      const entry = currentResumeAnnotationMap?.entries.get(comment.id);
      const matches = entry?.hits || [];
      const selected = Number.isInteger(comment.selected_occurrence) ? comment.selected_occurrence : -1;
      card.querySelectorAll(".proposal-location-list button").forEach(button => {
        const isSelected = Number(button.dataset.occurrence) === selected;
        button.classList.toggle("is-selected", isSelected);
        button.setAttribute("aria-pressed", String(isSelected));
      });
      const quote = proposalQuote(comment);
      const isLocated = matches.length > 0;
      const stale = comment.status === "stale" || (comment.status === "pending" && !!quote && !isLocated);
      const noChange = comment.status === "pending" && !!comment.rewrite?.original && comment.rewrite.original === comment.rewrite?.suggested;
      const status = card.querySelector(".proposal-status");
      if (status && comment.status === "pending" && !stale && isLocated) {
        status.textContent = noChange ? "建议文本与原文相同，无需应用。" : (matches.length > 1 && selected < 0 ? "待选择位置" : "待处理");
      }
      const apply = card.querySelector('[data-action="apply-rewrite"]');
      if (apply) {
        apply.disabled = stale || noChange || !isLocated || comment.status !== "pending" || !comment.rewrite?.original || !comment.rewrite?.suggested || (matches.length > 1 && selected < 0);
      }
    }

    function syncActiveProposalFromDocument(documentScroller) {
      const marks = Array.from(documentScroller.querySelectorAll(".quote-highlight"));
      if (!marks.length) return;
      const visibleTop = documentScroller.getBoundingClientRect().top + documentScroller.clientTop;
      const readingLine = visibleTop + Math.min(48, documentScroller.clientHeight * 0.12);
      let currentMark = null;
      let lastMark = null;
      for (const mark of marks) {
        lastMark = mark;
        const rects = Array.from(mark.getClientRects());
        if (rects.some(rect => rect.bottom >= readingLine)) { currentMark = mark; break; }
      }
      currentMark ||= lastMark;
      if (!currentMark) return;
      const comment = currentResumeAnnotationMap?.entries.get(currentMark.dataset.commentId)?.comment;
      if (!comment) return;
      const occurrence = Number(currentMark.dataset.occurrence);
      if (activeCommentId === comment.id && comment.selected_occurrence === occurrence) return;
      const advancesToNextComment = activeCommentId !== comment.id;
      selectProposal(comment, occurrence, "scroll", advancesToNextComment);
    }

    function scrollWithin(container, target, alignment = "nearest") {
      const containerRect = container.getBoundingClientRect();
      const targetRect = target.getBoundingClientRect();
      const visibleTop = containerRect.top + container.clientTop;
      const visibleBottom = visibleTop + container.clientHeight;
      let offset = 0;
      if (alignment === "center") offset = targetRect.top - visibleTop - (container.clientHeight - targetRect.height) / 2;
      else if (alignment === "start") offset = targetRect.top - visibleTop - 14;
      else if (targetRect.top < visibleTop) offset = targetRect.top - visibleTop;
      else if (targetRect.bottom > visibleBottom) offset = targetRect.bottom - visibleBottom;
      if (offset) container.scrollBy({ top: offset, behavior: "smooth" });
    }

    function renderResumeSection(section, content, tools, editing, advice) {
      content.replaceChildren(); tools.replaceChildren();
      const current = section.current_text ?? section.raw_text ?? "";
      if (!editing) {
        const rendered = renderResumeMarkdown(resumeDisplayText(section, current), advice.comments.filter(item => item.anchor_id === section.anchor_id));
        rendered.classList.add("resume-section-content");
        content.appendChild(rendered);
        tools.appendChild(renderSmallButton("编辑段落", () => renderResumeSection(section, content, tools, true, advice), `编辑${section.title}`));
        return;
      }
      const form = document.createElement("div"); form.className = "resume-section-edit";
      const editor = document.createElement("textarea"); editor.value = current; editor.setAttribute("aria-label", `${section.title} 当前简历内容`); form.appendChild(editor);
      const actions = document.createElement("div"); actions.className = "resume-section-edit-actions";
      const save = renderSmallButton("保存修改", () => {
        const updated = editor.value;
        section.current_text = updated;
        currentResumeByAnchor[section.anchor_id] = updated;
        for (const cached of Object.values(adviceCache)) {
          const matching = cached.advice.sections.find(item => item.anchor_id === section.anchor_id);
          if (matching) matching.current_text = updated;
          for (const proposal of cached.advice.comments.filter(item => item.anchor_id === section.anchor_id && item.status === "pending")) {
            if (updated !== (matching?.baseline_text ?? matching?.raw_text ?? "") || (proposal.rewrite?.original && !updated.includes(proposal.rewrite.original))) proposal.status = "stale";
          }
        }
        renderAdvice(advice);
      }, "保存当前简历段落");
      const cancel = renderSmallButton("取消", () => renderResumeSection(section, content, tools, false, advice), "取消本次编辑");
      actions.append(save, cancel); form.appendChild(actions); content.appendChild(form);
      editor.focus();
    }

    function refreshProposalList(advice, list, annotationMap = currentResumeAnnotationMap) {
      list.replaceChildren();
      const all = advice.comments || [];
      if (!all.length) {
        appendParagraphWithClass(list, "本次分析没有返回修改批注，因此没有对应高亮。请重新分析。", "proposal-empty-state");
        return;
      }
      const active = all.filter(comment => !["rejected", "ignored"].includes(comment.status));
      const ordered = annotationMap?.orderedComments || active;
      const visible = ordered.filter(comment => active.includes(comment));
      visible.slice(0, 5).forEach(comment => renderProposalCard(advice, comment, list, false, annotationMap));
      const overflow = visible.slice(5);
      if (overflow.length) {
        const details = document.createElement("details"); details.className = "proposal-history";
        const summary = document.createElement("summary"); summary.textContent = `其余建议（${overflow.length}）`; details.appendChild(summary);
        overflow.forEach(comment => renderProposalCard(advice, comment, details, false, annotationMap)); list.appendChild(details);
      }
      const processed = all.filter(comment => ["rejected", "ignored"].includes(comment.status));
      if (processed.length) {
        const details = document.createElement("details"); details.className = "proposal-history";
        const summary = document.createElement("summary"); summary.textContent = `已处理（${processed.length}）`; details.appendChild(summary);
        processed.forEach(comment => renderProposalCard(advice, comment, details, true, annotationMap)); list.appendChild(details);
      }
    }

    function renderProposalCard(advice, comment, list, processed = false, annotationMap = currentResumeAnnotationMap) {
      const entry = annotationMap?.entries.get(comment.id);
      const isLocated = !!entry?.hits?.length;
      const card = document.createElement("article"); card.className = "comment-card proposal-card"; card.id = `proposal-${comment.id}`;
      if (comment.status === "stale") card.classList.add("is-stale"); if (comment.status === "accepted") card.classList.add("is-accepted");
      if (comment.id === activeCommentId) card.classList.add("is-selected");
      card.addEventListener("click", event => { if (!event.target.closest("button")) selectProposal(comment); });
      const heading = document.createElement("h3"); heading.textContent = `${!isLocated ? processed ? "已处理 · " : "未定位 · " : ""}${comment.title || "修改建议"}`; card.appendChild(heading);
      const quote = proposalQuote(comment); const matches = entry?.hits || [];
      const stale = comment.status === "stale" || (comment.status === "pending" && !!quote && matches.length === 0);
      const noChange = comment.status === "pending" && !!comment.rewrite?.original && comment.rewrite.original === comment.rewrite?.suggested;
      if (stale && !["accepted", "rejected", "ignored"].includes(comment.status)) comment.status = "stale";
      appendParagraphWithClass(card, `${priorityLabel(comment.priority)} · ${comment.summary || ""}`, "comment-summary");
      if (comment.rewrite?.original || comment.rewrite?.suggested) {
        appendLabel(card, "原文"); const old = document.createElement("pre"); old.textContent = comment.rewrite.original || "未提供可精确替换的原句"; card.appendChild(old);
        appendLabel(card, "建议文本"); const next = document.createElement("pre"); next.textContent = comment.rewrite.suggested || "无改写提案"; card.appendChild(next);
      }
      appendLabel(card, "修改理由"); appendParagraphWithClass(card, comment.reason || comment.summary || "", "comment-detail");
      for (const [label, values] of [["JD 依据", comment.details?.jd_evidence], ["简历事实依据", comment.details?.resume_evidence], ["待补证据", comment.missing_evidence], ["面试追问", comment.interview_questions]]) if (values?.length) { appendLabel(card, label); card.appendChild(renderBulletList(values)); }
      if (comment.details?.risk) { appendLabel(card, "事实风险"); appendParagraphWithClass(card, comment.details.risk, "comment-detail"); }
      const selected = Number.isInteger(comment.selected_occurrence) ? comment.selected_occurrence : -1;
      if (matches.length > 1 && selected < 0) {
        appendParagraphWithClass(card, `原文出现 ${matches.length} 次，请选择要修改的位置。`, "comment-detail");
        const locations = document.createElement("div"); locations.className = "proposal-location-list";
        matches.forEach((hit, matchIndex) => {
          const location = renderSmallButton(`位置 ${matchIndex + 1}：${hit.context}`, () => selectProposal(comment, matchIndex));
          location.dataset.occurrence = String(matchIndex);
          location.setAttribute("aria-pressed", "false");
          locations.appendChild(location);
        }); card.appendChild(locations);
      }
      const labels = { accepted: "已应用", rejected: "已忽略", ignored: "已忽略", stale: "已过期" };
      const status = document.createElement("p"); status.className = "comment-detail proposal-status";
      status.textContent = stale ? "提案已过期或无法定位：对应原文已变化，请重新分析。" : noChange ? "建议文本与原文相同，无需应用。" : (!isLocated && !labels[comment.status] ? "无法定位原文，请重新分析。" : (labels[comment.status] || (matches.length > 1 && selected < 0 ? "待选择位置" : "待处理"))); card.appendChild(status);
      const actions = document.createElement("div"); actions.className = "comment-actions";
      if (comment.status === "accepted") {
        const undo = renderSmallButton("↶", undoResumeEdit, "撤销此条修改"); undo.classList.add("icon-action", "proposal-undo-button"); undo.disabled = resumeUndo.length === 0 || resumeUndo.at(-1)?.comment !== comment; actions.appendChild(undo);
      } else if (processed) {
        actions.appendChild(renderSmallButton("恢复建议", () => { comment.status = "pending"; comment.selected_occurrence = undefined; renderAdvice(advice); }));
      } else {
        const apply = renderSmallButton("应用改写", () => acceptProposal(advice, comment), "先核对原文与建议文本，再应用到当前简历");
        apply.dataset.action = "apply-rewrite";
        apply.disabled = stale || noChange || !isLocated || comment.status !== "pending" || !comment.rewrite?.original || !comment.rewrite?.suggested || (matches.length > 1 && selected < 0);
        const ignore = renderSmallButton("忽略", () => { comment.status = "ignored"; if (activeCommentId === comment.id) activeCommentId = ""; renderAdvice(advice); }); ignore.disabled = comment.status !== "pending";
        actions.append(apply, ignore);
      }
      card.appendChild(actions); list.appendChild(card);
    }

    function acceptProposal(advice, comment) {
      const original = comment.rewrite?.original || "";
      const mappedHits = currentResumeAnnotationMap?.entries.get(comment.id)?.hits || [];
      if (!original || !comment.rewrite?.suggested || !mappedHits.length) { comment.status = "stale"; renderAdvice(advice); return; }
      if (original === comment.rewrite.suggested) { setStatus("建议文本与原文相同，没有可应用的变化。", "无需修改", "is-warning"); return; }
      if (mappedHits.length > 1 && !Number.isInteger(comment.selected_occurrence)) { selectProposal(comment); return; }
      const index = mappedHits.length > 1 ? comment.selected_occurrence : 0;
      const hit = mappedHits[index];
      if (!hit || !Number.isInteger(hit.sourceStart) || !Number.isInteger(hit.sourceEnd)) { comment.status = "stale"; renderAdvice(advice); return; }
      const start = hit.sourceStart;
      const updated = currentResumeMarkdown.slice(0, start) + comment.rewrite.suggested + currentResumeMarkdown.slice(hit.sourceEnd);
      if (updated === currentResumeMarkdown) { setStatus("未产生文本变化，请重新分析该建议。", "未修改", "is-warning"); return; }
      resumeUndo.push({
        original_text: currentResumeMarkdown,
        applied_text: updated,
        comment,
        word_operation_count: wordRewriteOperations.length,
      });
      if (originalResumeDocxBase64) {
        wordRewriteOperations.push({type: "rewrite", original, suggested: comment.rewrite.suggested, occurrence: index});
      }
      currentResumeMarkdown = uploadedResumeText = updated; advice.source_markdown = updated; comment.status = "accepted"; comment.applied_text = comment.rewrite.suggested;
      comment.applied_occurrence = index;
      comment.selected_occurrence = 0;
      for (const cached of Object.values(adviceCache)) {
        cached.advice.source_markdown = updated;
        refreshPendingProposalStates(cached.advice, updated);
      }
      activeCommentId = comment.id; renderAdvice(advice);
      setStatus(`已应用改写：第 ${index + 1} 个匹配位置已更新。`, "已应用", "is-success");
      requestAnimationFrame(() => {
        const documentScroller = document.querySelector(".resume-review-document");
        const appliedMark = document.getElementById(`quote-${comment.id}-${Math.max(0, comment.selected_occurrence)}`);
        if (documentScroller && appliedMark) scrollWithin(documentScroller, appliedMark, "start");
      });
    }

    function undoResumeEdit() {
      const edit = resumeUndo.at(-1); if (!edit) return;
      if (currentResumeMarkdown !== edit.applied_text) { setStatus("接受后的文本已变化，无法安全撤销。请重新分析。", "需确认", "is-warning"); return; }
      resumeUndo.pop();
      if (Number.isInteger(edit.word_operation_count)) wordRewriteOperations.length = edit.word_operation_count;
      currentResumeMarkdown = uploadedResumeText = edit.original_text; edit.comment.status = "pending"; edit.comment.selected_occurrence = undefined; delete edit.comment.applied_text;
      for (const cached of Object.values(adviceCache)) {
        cached.advice.source_markdown = currentResumeMarkdown;
        refreshPendingProposalStates(cached.advice, currentResumeMarkdown, true);
      }
      const cached = adviceCache[activeCategoryId]; if (cached) renderAdvice(cached.advice);
    }

    function syncAdviceWithCurrentResume(advice) {
      advice.source_markdown = currentResumeMarkdown;
      refreshPendingProposalStates(advice, currentResumeMarkdown);
    }

    function refreshPendingProposalStates(advice, text, reviveStale = false) {
      const comments = advice.comments || [];
      if (reviveStale) for (const comment of comments.filter(item => item.status === "stale")) comment.status = "pending";
      const positions = buildResumeAnnotationMap(text, comments);
      for (const comment of comments.filter(item => item.status === "pending")) {
        comment.selected_occurrence = undefined;
        const entry = positions.entries.get(comment.id);
        if (!entry?.hits.length) comment.status = "stale";
      }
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
        block.appendChild(renderCommentCard(advice, active));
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
      for (const comment of pageComments) {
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

    function renderCommentCard(advice, comment) {
      const card = document.createElement("div");
      card.className = "comment-card";
      if (comment.status === "done") card.classList.add("is-done");
      if (comment.status === "ignored") card.classList.add("is-ignored");

      const row = document.createElement("div");
      row.className = "comment-title-row";
      const meta = document.createElement("div");
      meta.className = "comment-meta";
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
      if (section?.kind === "basic") return section.subtitle || title;
      if (section?.kind === "internship_project") {
        return title.split(/\\s+-\\s+/, 2)[1] || title;
      }
      return title;
    }

    function sectionDisplaySubtitle(section) {
      if (section?.kind === "basic") return section.title || "";
      if (section?.kind === "internship_project") return [section.title.split(/\\s+-\\s+/, 2)[0], section.subtitle].filter(Boolean).join(" · ");
      return section?.subtitle || "";
    }

    function resumeDisplayText(section, text) {
      if (!["internship_project", "project"].includes(section?.kind)) return text;
      const expected = section.kind === "internship_project" ? section.title.split(/\\s+-\\s+/, 2)[1] : section.title;
      const lines = String(text || "").split("\\n");
      const first = lines.findIndex(line => line.trim());
      if (first < 0) return text;
      const match = lines[first].trim().match(/^\\*\\*(.+?)\\*\\*$/);
      const found = match?.[1].replace(/^\\d+[、.]\\s*/, "").trim();
      if (found && found === expected) lines.splice(first, 1);
      return lines.join("\\n").trim();
    }

    function isHiddenResumeSection(section) {
      return !section || section.kind === "basic" || section.anchor_id === "basic:info";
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

    function parseResumeMarkdownBlocks(text) {
      const blocks = [];
      const source = String(text || "");
      const linePattern = /[^\\r\\n]+/g;
      let lineMatch;
      while ((lineMatch = linePattern.exec(source))) {
        const rawLine = lineMatch[0];
        const trimmed = rawLine.trim();
        if (!trimmed) continue;
        const leading = rawLine.length - rawLine.trimStart().length;
        const lineStart = lineMatch.index + leading;
        const heading = trimmed.match(/^(#{1,4}\s+)(.+)$/);
        if (heading) blocks.push({ type: "heading", text: heading[2], sourceStart: lineStart + heading[1].length });
        else {
          const bullet = trimmed.match(/^([-*]\s+)(.+)$/);
          const ordered = trimmed.match(/^(\d+[.)]\s+)(.+)$/);
          if (bullet) blocks.push({ type: "ul", text: bullet[2], sourceStart: lineStart + bullet[1].length });
          else if (ordered) blocks.push({ type: "ol", text: ordered[2], sourceStart: lineStart + ordered[1].length });
          else blocks.push({ type: "p", text: trimmed, sourceStart: lineStart });
        }
      }
      return blocks;
    }

    function buildResumeAnnotationMap(text, comments) {
      const blocks = parseResumeMarkdownBlocks(text);
      const allComments = (comments || []).filter(comment => !["ignored", "rejected"].includes(comment.status));
      const sourceOrder = allComments.filter(comment => comment.status !== "stale");
      const entries = new Map(allComments.map((comment, originalIndex) => [comment.id, { comment, originalIndex, hits: [], conflict: false }]));
      for (let blockIndex = 0; blockIndex < blocks.length; blockIndex++) {
        const block = blocks[blockIndex];
        const searchable = markdownSearchText(block.text);
        for (const comment of sourceOrder) {
          const entry = entries.get(comment.id);
          const quote = unescapeMarkdown(proposalQuote(comment) || comment.target_quote || "").trim().replace(/^#{1,4}\s+/, "").replace(/^(?:[-*]|\d+[.)])\s+/, "");
          const searchableQuote = markdownSearchText(quote).text.replace(/^(?:#{1,4}\s+|(?:[-*•]|\d+[、.)])\s+)/, "").trim();
      if (!searchableQuote) continue;
          let from = 0;
          while (from <= searchable.text.length - searchableQuote.length) {
            const visibleStart = searchable.text.indexOf(searchableQuote, from);
            if (visibleStart < 0) break;
            const visibleEnd = visibleStart + searchableQuote.length;
            const start = searchable.offsets[visibleStart];
            const end = searchable.offsets[visibleEnd - 1] + 1;
            const bounds = expandHighlightBounds(block.text, start, end);
            const context = block.text.slice(Math.max(0, start - 24), Math.min(block.text.length, end + 24)).replace(/\s+/g, " ");
            entry.hits.push({
              comment, blockIndex, start: bounds.start, end: bounds.end, visibleStart, context,
              sourceStart: block.sourceStart + start,
              sourceEnd: block.sourceStart + end,
            });
            from = visibleStart + 1;
          }
        }
      }

      const orderedComments = [...allComments].sort((a, b) => {
        const ah = entries.get(a.id)?.hits[0], bh = entries.get(b.id)?.hits[0];
        if (ah && bh) return ah.blockIndex - bh.blockIndex || ah.start - bh.start || entries.get(a.id).originalIndex - entries.get(b.id).originalIndex;
        if (ah) return -1;
        if (bh) return 1;
        return entries.get(a.id).originalIndex - entries.get(b.id).originalIndex;
      });
      for (const comment of orderedComments) {
        const entry = entries.get(comment.id);
        entry.hits.sort((a, b) => a.blockIndex - b.blockIndex || a.start - b.start);
        entry.hits.forEach((hit, occurrence) => { hit.occurrence = occurrence; });
      }
      const hitsByBlock = blocks.map(() => []);
      for (const entry of entries.values()) for (const hit of entry.hits) hitsByBlock[hit.blockIndex].push(hit);
      for (const hits of hitsByBlock) hits.sort((a, b) => a.start - b.start || b.end - a.end);
      return { blocks, entries, orderedComments, hitsByBlock };
    }

    function renderResumeMarkdown(text, comments, annotationMap = null) {
      const container = document.createElement("div");
      container.className = "resume-doc-text";
      const map = annotationMap || buildResumeAnnotationMap(text, comments || []);
      let list = null;
      let listType = "";
      const closeList = () => {
        if (list) {
          container.appendChild(list);
          list = null;
          listType = "";
        }
      };
      for (let blockIndex = 0; blockIndex < map.blocks.length; blockIndex++) {
        const block = map.blocks[blockIndex];
        if (block.type === "heading") {
          closeList();
          const h = document.createElement("h4");
          h.appendChild(renderHighlightedText(block.text, map.hitsByBlock[blockIndex]));
          container.appendChild(h);
          continue;
        }
        if (block.type === "ul") {
          if (!list || listType !== "ul") {
            closeList();
            list = document.createElement("ul");
            listType = "ul";
          }
          const li = document.createElement("li");
          li.appendChild(renderHighlightedText(block.text, map.hitsByBlock[blockIndex]));
          list.appendChild(li);
          continue;
        }
        if (block.type === "ol") {
          if (!list || listType !== "ol") {
            closeList();
            list = document.createElement("ol");
            listType = "ol";
          }
          const li = document.createElement("li");
          li.appendChild(renderHighlightedText(block.text, map.hitsByBlock[blockIndex]));
          list.appendChild(li);
          continue;
        }
        closeList();
        const p = document.createElement("p");
        p.appendChild(renderHighlightedText(block.text, map.hitsByBlock[blockIndex]));
        container.appendChild(p);
      }
      closeList();
      if (!container.childNodes.length) appendParagraph(container, "暂无原文");
      return container;
    }

    function unescapeMarkdown(text) {
      return String(text || "").replace(/\\\\([\\-*_[\\]()`])/g, "$1");
    }

    function markdownSearchText(text) {
      const source = String(text || "");
      let visible = "";
      const offsets = [];
      let bold = false;
      let code = false;
      for (let i = 0; i < source.length;) {
        const link = source.slice(i).match(/^\\[([^\\]]+)\\]\\(https?:\\/\\/[^)]+\\)/);
        if (link) {
          for (let j = 0; j < link[1].length; j++) { visible += link[1][j]; offsets.push(i + 1 + j); }
          i += link[0].length;
          continue;
        }
        if (source[i] === "\\\\" && i + 1 < source.length) {
          visible += source[i + 1]; offsets.push(i + 1); i += 2; continue;
        }
        if (source[i] === "`" && (code || source.indexOf("`", i + 1) >= 0)) { code = !code; i++; continue; }
        if (!code && source.startsWith("**", i) && (bold || source.indexOf("**", i + 2) >= 0)) { bold = !bold; i += 2; continue; }
        visible += source[i]; offsets.push(i); i++;
      }
      let normalized = "";
      const normalizedOffsets = [];
      for (let index = 0; index < visible.length; index++) {
        const char = visible[index];
        if (/\s/.test(char)) {
          if (normalized && !normalized.endsWith(" ")) { normalized += " "; normalizedOffsets.push(offsets[index]); }
          continue;
        }
        if (char === ":" || char === "：") {
          while (normalized.endsWith(" ")) { normalized = normalized.slice(0, -1); normalizedOffsets.pop(); }
          normalized += ":"; normalizedOffsets.push(offsets[index]);
          while (index + 1 < visible.length && /\s/.test(visible[index + 1])) index++;
          continue;
        }
        normalized += char; normalizedOffsets.push(offsets[index]);
      }
      if (normalized.endsWith(" ")) { normalized = normalized.slice(0, -1); normalizedOffsets.pop(); }
      return { text: normalized, offsets: normalizedOffsets };
    }

    function renderHighlightedText(text, hits = []) {
      const fragment = document.createDocumentFragment();
      let cursor = 0;
      for (const hit of hits) {
        if (hit.start < cursor) continue;
        appendInlineMarkdown(fragment, text.slice(cursor, hit.start));
      const mark = document.createElement("span");
      mark.className = `quote-highlight${hit.comment.id === activeCommentId && Number(hit.comment.selected_occurrence) === hit.occurrence ? " is-selected" : ""}`;
      mark.id = `quote-${hit.comment.id}-${hit.occurrence}`;
      mark.dataset.commentId = hit.comment.id; mark.dataset.occurrence = String(hit.occurrence);
      mark.tabIndex = 0; mark.setAttribute("role", "button"); mark.setAttribute("aria-label", `定位到批注：${hit.comment.title || "修改建议"}`);
      mark.addEventListener("click", event => { event.stopPropagation(); selectProposal(hit.comment, hit.occurrence, "highlight"); });
        appendInlineMarkdown(mark, text.slice(hit.start, hit.end));
        fragment.appendChild(mark);
        cursor = hit.end;
      }
      appendInlineMarkdown(fragment, text.slice(cursor));
      return fragment;
    }

    function expandHighlightBounds(text, start, end) {
      let expandedStart = start;
      let expandedEnd = end;
      const delimiters = [];
      for (let index = 0; index < text.length - 1; index++) {
        if (text.startsWith("**", index)) { delimiters.push(index); index++; }
      }
      for (let index = 0; index + 1 < delimiters.length; index += 2) {
        const open = delimiters[index];
        const close = delimiters[index + 1];
        const contentStart = open + 2;
        if (expandedStart < close && expandedEnd > contentStart) {
          expandedStart = Math.min(expandedStart, open);
          expandedEnd = Math.max(expandedEnd, close + 2);
        }
      }
      return { start: expandedStart, end: expandedEnd };
    }

    function appendInlineMarkdown(parent, text) {
      let cursor = 0;
      while (cursor < text.length) {
        const tokenPattern = /\\*\\*|`|\\[[^\\]]+\\]\\(https?:\\/\\/[^)]+\\)/g;
        tokenPattern.lastIndex = cursor;
        const token = tokenPattern.exec(text);
        if (!token) {
          parent.appendChild(document.createTextNode(text.slice(cursor)));
          return;
        }
        const start = token.index;
        if (start > cursor) parent.appendChild(document.createTextNode(text.slice(cursor, start)));
        if (token[0] === "**") {
          const end = text.indexOf("**", start + 2);
          if (end < 0) { parent.appendChild(document.createTextNode(text.slice(start))); return; }
          const strong = document.createElement("strong"); strong.textContent = text.slice(start + 2, end); parent.appendChild(strong); cursor = end + 2;
        } else if (token[0] === "`") {
          const end = text.indexOf("`", start + 1);
          if (end < 0) { parent.appendChild(document.createTextNode(text.slice(start))); return; }
          const code = document.createElement("code"); code.textContent = text.slice(start + 1, end); parent.appendChild(code); cursor = end + 1;
        } else {
          const match = token[0].match(/^\\[([^\\]]+)\\]\\((https?:\\/\\/[^)]+)\\)$/);
          const link = document.createElement("a"); link.textContent = match[1]; link.href = match[2]; link.target = "_blank"; link.rel = "noopener noreferrer"; parent.appendChild(link); cursor = start + token[0].length;
        }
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

    const LOCAL_CATEGORY_LABELS = { contact: "联系方式", basics: "基本信息", dates: "时间段", sections: "段落结构" };
    const LOCAL_SEVERITY_LABELS = { blocker: "阻断", warning: "警告", tip: "建议" };
    function scoreToneClass(score) {
      if (score >= 80) return "";
      if (score >= 55) return "is-warning";
      return "is-error";
    }
    function renderSeverityBadge(severity) {
      const badge = document.createElement("span");
      badge.className = `severity-badge ${severity}`;
      badge.textContent = LOCAL_SEVERITY_LABELS[severity] || severity;
      return badge;
    }
    function renderCoverageChips(container, terms, className, emptyText) {
      const label = document.createElement("p");
      label.className = "coverage-group-label";
      label.textContent = emptyText;
      container.appendChild(label);
      if (!terms.length) return;
      const chips = document.createElement("div");
      chips.className = "coverage-chips";
      for (const term of terms) {
        const chip = document.createElement("span");
        chip.className = `coverage-chip ${className}`;
        chip.textContent = term;
        chips.appendChild(chip);
      }
      container.appendChild(chips);
    }
    function renderLocalReport(report, jdCoverage, categoryLabel) {
      const root = document.createElement("section");
      root.className = "local-report";
      const scoreCard = document.createElement("div");
      scoreCard.className = "local-report-score";
      const number = document.createElement("div");
      number.className = `local-report-score-number ${scoreToneClass(report.score)}`;
      number.textContent = String(report.score);
      const meta = document.createElement("div");
      meta.className = "local-report-score-meta";
      const title = document.createElement("strong");
      title.textContent = `本地体检完成：${report.passed_checks}/${report.applicable_checks} 项检查通过`;
      const note = document.createElement("small");
      note.textContent = report.capped_by.length
        ? `总分被「${report.capped_by.join("、")}」问题限制封顶；以下检查完全在本地运行，不发送任何内容到模型服务。`
        : "以下检查完全在本地运行，不发送任何内容到模型服务；文风类建议不计入评分。";
      meta.append(title, note);
      scoreCard.append(number, meta);
      root.appendChild(scoreCard);

      const categories = document.createElement("div");
      categories.className = "local-report-categories";
      for (const entry of report.categories) {
        const card = document.createElement("div");
        card.className = "local-report-category";
        const head = document.createElement("div");
        head.className = "local-report-category-head";
        const name = document.createElement("span");
        name.textContent = LOCAL_CATEGORY_LABELS[entry.category] || entry.category;
        const value = document.createElement("span");
        value.textContent = `${entry.score}`;
        head.append(name, value);
        const bar = document.createElement("div");
        bar.className = "local-report-category-bar";
        const fill = document.createElement("i");
        fill.style.width = `${entry.score}%`;
        fill.className = scoreToneClass(entry.score);
        bar.appendChild(fill);
        const detail = document.createElement("small");
        detail.textContent = `${entry.passed}/${entry.applicable} 项通过 · 权重 ${entry.weight}%`;
        card.append(head, bar, detail);
        categories.appendChild(card);
      }
      root.appendChild(categories);

      if (!report.findings.length) {
        const perfect = document.createElement("div");
        perfect.className = "local-report-finding";
        const head = document.createElement("div");
        head.className = "local-report-finding-head";
        const badge = renderSeverityBadge("pass");
        badge.textContent = "通过";
        const strong = document.createElement("strong");
        strong.textContent = "没有发现可机检的问题";
        head.append(badge, strong);
        perfect.appendChild(head);
        root.appendChild(perfect);
      }
      for (const finding of report.findings) {
        const card = document.createElement("div");
        card.className = "local-report-finding";
        const head = document.createElement("div");
        head.className = "local-report-finding-head";
        const strong = document.createElement("strong");
        strong.textContent = finding.title;
        head.append(renderSeverityBadge(finding.severity), strong);
        const body = document.createElement("p");
        body.textContent = finding.body;
        card.append(head, body);
        root.appendChild(card);
      }

      if (jdCoverage && jdCoverage.total_terms > 0) {
        const coverage = document.createElement("div");
        coverage.className = "local-report-coverage";
        const heading = document.createElement("h4");
        heading.textContent = `JD 关键词覆盖（${categoryLabel || "当前分类"}）`;
        const summary = document.createElement("p");
        summary.textContent = `命中 ${jdCoverage.matched_count}/${jdCoverage.total_terms} 个术语` +
          (jdCoverage.stuffed_terms.length ? `；以下词出现频率远高于 JD 本身，有堆砌嫌疑：${jdCoverage.stuffed_terms.join("、")}` : "") +
          "。覆盖数与体检分数分开统计，覆盖不代表匹配度。";
        coverage.append(heading, summary);
        renderCoverageChips(coverage, jdCoverage.missing_terms, "is-missing", "简历中未出现");
        renderCoverageChips(coverage, jdCoverage.matched_terms, "", "简历已覆盖");
        root.appendChild(coverage);
      }
      return root;
    }
    async function runLocalChecks() {
      const text = currentResumeMarkdown || uploadedResumeText;
      if (!text) { setStatus("请先上传简历文件", "待上传", "is-warning"); return; }
      localChecksButton.disabled = true;
      setStatus("正在本地体检", "检查中", "");
      try {
        const response = await fetch("/api/resume/checks", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ resume_text: text, category_id: activeCategoryId || "" }),
        });
        const result = await response.json();
        if (!result.ok) throw new Error(result.error || "本地体检失败。");
        const category = jdCategories.find(item => item.id === activeCategoryId);
        adviceOutput.replaceChildren(renderLocalReport(result.report, result.jd_coverage, category?.label));
        setStatus("本地体检完成", "已完成", "is-success");
      } catch (error) {
        setStatus(error.message || "本地体检失败", "失败", "is-error");
      } finally {
        localChecksButton.disabled = false;
      }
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
      const industries = new Map();
      for (const item of opportunities) {
        const label = String(item.industry || "").trim();
        const key = item.industry_key || industryFilterKey(label);
        if (!label || !key) continue;
        const prior = industries.get(key);
        if (!prior || label.length < prior.length) industries.set(key, label);
      }
      for (const [key, label] of [...industries.entries()].sort((left, right) => left[1].localeCompare(right[1], "zh-CN"))) {
        opportunityIndustry.add(new Option(label, key));
      }
      if (!industries.size) opportunityIndustry.add(new Option("暂无可用行业", "", true, true));
      opportunityIndustry.value = industries.has(selectedIndustry) ? selectedIndustry : "";
      renderOpportunities();
    }

    function industryFilterKey(value) {
      const parts = String(value || "").normalize("NFKC").toLocaleLowerCase().split(/[,，、/|]+/).map(part => part.replace(/\s+/g, "")).filter(Boolean);
      return [...new Set(parts)].sort().join("、");
    }

    function openIndustryMappingDialog() {
      industryMappingRows.replaceChildren();
      const categories = new Map();
      for (const item of opportunities) {
        const source = String(item.industry_source || item.industry || "").trim();
        const key = industryFilterKey(source);
        if (!key) continue;
        const current = categories.get(key);
        if (!current || source.length < current.source.length) categories.set(key, {source, target:item.industry_mapping || item.industry || source});
      }
      for (const {source, target} of [...categories.values()].sort((left, right) => left.source.localeCompare(right.source, "zh-CN"))) {
        const row = document.createElement("label"); row.className = "industry-mapping-row";
        const sourceLabel = document.createElement("span"); sourceLabel.textContent = source; sourceLabel.title = source;
        const arrow = document.createElement("span"); arrow.textContent = "→"; arrow.setAttribute("aria-hidden", "true");
        const input = document.createElement("input"); input.type = "text"; input.value = target; input.maxLength = 80; input.dataset.sourceIndustry = source; input.setAttribute("aria-label", `将${source}归为`);
        row.append(sourceLabel, arrow, input); industryMappingRows.append(row);
      }
      industryMappingDialog.showModal();
    }

    async function saveIndustryCategoryMappings() {
      const inputs = [...industryMappingRows.querySelectorAll("input[data-source-industry]")];
      saveIndustryMappings.disabled = true;
      try {
        const response = await fetch("/api/job-catalog/industry-mappings", {method:"POST", headers:{"content-type":"application/json"}, body:JSON.stringify({mappings:inputs.map(input => ({source:input.dataset.sourceIndustry, target:input.value.trim()}))})});
        const result = await readJsonResponse(response, "保存分类失败");
        if (!result.ok) throw new Error(result.error || "保存分类失败");
        industryMappingDialog.close();
        await loadOpportunities();
        setStatus("行业分类已整理并保存到本机。", "已保存", "is-success");
      } catch (error) {
        setStatus(error.message || "保存分类失败", "需要处理", "is-error");
      } finally {
        saveIndustryMappings.disabled = false;
      }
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
        ["已投", companyRows.filter(group => group.records.some(item => item.applied)).length, "已投"],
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
        if (opportunityIndustry.value && !records.some(item => (item.industry_key || industryFilterKey(item.industry)) === opportunityIndustry.value)) return false;
        const searchable = `${group.company} ${records.map(item => `${item.company} ${item.job} ${item.location}`).join(" ")}`;
        return !query || normalize(searchable).includes(query);
      });
      const totalPages = Math.max(1, Math.ceil(filtered.length / OPPORTUNITY_PAGE_SIZE));
      opportunityPage = Math.min(Math.max(1, opportunityPage), totalPages);
      const visible = filtered.slice((opportunityPage - 1) * OPPORTUNITY_PAGE_SIZE, opportunityPage * OPPORTUNITY_PAGE_SIZE);
      renderOpportunityPagination(filtered.length, totalPages);
      const wrap = document.createElement("div"); wrap.className = "job-catalog-table-wrap";
      const table = document.createElement("table"); table.className = "job-catalog-table";
      table.innerHTML = "<thead><tr><th>公司</th><th>截止</th><th>城市</th><th>内推码</th><th>官网投递</th><th>标记</th></tr></thead>";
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

    function opportunityTimestamp(item) {
      const raw = item.raw && typeof item.raw === "object" ? item.raw : {};
      const value = item.source_updated_at || raw.updated_at || raw.updatedAt || raw.updated_time || raw.update_time || raw.updateTime || raw.created_at || raw.createdAt || raw.created_time || raw.modified_time || raw.last_modified_time || raw.lastModifiedTime || raw["更新时间"] || raw["更新日期"] || raw["发布时间"] || raw["发布日期"] || raw["创建时间"];
      if (value === null || value === undefined || value === "") return 0;
      if (typeof value === "number" || /^\d{10,13}$/.test(String(value).trim())) {
        const numeric = Number(value);
        return numeric < 100000000000 ? numeric * 1000 : numeric;
      }
      const normalized = String(value).trim().replace(/年|[-/.]/g, "-").replace(/月/g, "-").replace(/日/g, "");
      const parsed = Date.parse(normalized);
      return Number.isFinite(parsed) ? parsed : 0;
    }

    function renderOpportunityItem(group, records) {
      const tr = document.createElement("tr");
      const company = document.createElement("td");
      const companyName = document.createElement("strong"); companyName.className = "company-name"; companyName.textContent = group.company || "—";
      const introductions = uniqueText(group.records.map(item => item.note));
      const companyRoles = uniqueText(records.map(item => {
        const role = ["岗位方向概览", "查看概览"].includes(String(item.job || "").trim()) ? "概览" : (item.job || "岗位未分类");
        return `${role}${item.location ? ` · ${item.location}` : ""}`;
      }));
      companyName.title = [companyRoles.length ? `岗位：${companyRoles.join("、")}` : "", introductions.join("\\n\\n")].filter(Boolean).join("\\n\\n") || group.company || "";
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
      if (links.length) {
        const latestLinkedRecord = records.filter(item => links.includes(item.apply_url)).reduce((latest, item) => {
          if (!latest || opportunityTimestamp(item) > opportunityTimestamp(latest)) return item;
          return latest;
        }, null);
        const selectedLink = latestLinkedRecord.apply_url;
        const linkedRecords = records.filter(item => item.apply_url === selectedLink);
        const controls = document.createElement("div"); controls.className = "job-apply-controls";
        const linkedRecord = () => linkedRecords.find(item => item.intent) || linkedRecords[0];
        const link = document.createElement("button"); link.type = "button"; link.className = "job-apply-button";
        const refreshLabel = () => { const selected = linkedRecord(); link.textContent = "去投递 ↗"; link.title = selected?.intent?.detail || "打开招聘官网并跟踪投递进度"; };
        refreshLabel();
        link.addEventListener("click", () => beginOpportunityApplication(linkedRecord(), selectedLink, link)); controls.append(link); apply.append(controls);
      }
      else { apply.textContent = "暂无官网链接"; apply.className = "job-apply-hint"; apply.title = "内推码仅供官网填写；请在机会来源中补充有效的内推链接后再启动跟踪。"; }
      const mark = document.createElement("td");
      const actions = document.createElement("div"); actions.className = "job-mark-actions";
      for (const value of ["收藏", "已投", "不投"]) {
        const markedCount = records.filter(item => item.mark === value).length;
        const allMarked = records.length > 0 && markedCount === records.length;
        const appliedAction = value === "已投";
        const personalApplied = appliedAction && records.some(item => item.application_linked || (item.application_company_matches || []).length);
        const label = value === "收藏" ? (allMarked ? "★" : "☆") : appliedAction ? (personalApplied ? "个人进度已投" : allMarked ? "已标记已投" : "标记已投") : "不投";
        const button = document.createElement("button"); button.type = "button"; button.textContent = label;
        if (records.some(item => item.mark === value) && value !== "已投") button.className = "is-active";
        if (appliedAction && (personalApplied || allMarked)) button.classList.add("is-applied");
        if (appliedAction && personalApplied) {
          button.disabled = true;
          button.title = "个人进度中已有该公司的投递记录；该公司级已投状态以个人进度为准";
          button.setAttribute("aria-label", button.title);
        } else if (appliedAction && allMarked) {
          button.title = "已手动标记该公司已投；点击取消标记";
        } else if (appliedAction) {
          button.title = "将该公司标记为已投";
        }
        button.addEventListener("click", async () => {
          const body = {company_key:records[0].company_group_key,mark:allMarked?"":value};
          const endpoint = "/api/job-catalog/mark";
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

    async function beginOpportunityApplication(item, siteUrl, button) {
      if (button.dataset.jatPending === "true") return;
      setApplicationButtonPending(button, true);
      try {
        const response = await fetch("/api/job-catalog/intents", {method:"POST", headers:{"content-type":"application/json"}, body:JSON.stringify({job_id:item.id, company:item.company, job:item.job})});
        const result = await response.json();
        if (!result.ok) throw new Error(result.error || "无法保存投递跟踪状态");
        startLoginCapture(siteUrl, result.company_key, button, result.intent_id, item.company);
      } catch (error) {
        setApplicationButtonPending(button, false);
        window.open(siteUrl, "_blank", "noopener,noreferrer");
        setStatus(`官网已打开，但 Tracker 无法保存本次跟踪：${error.message || "请稍后重试"}。投递后可从官网个人记录页手动捕获。`, "仅打开官网", "is-warning");
      }
    }

    function setApplicationButtonPending(button, pending) {
      if (button.classList.contains("job-apply-button")) {
        button.dataset.jatPending = String(pending);
        button.style.pointerEvents = pending ? "none" : "";
        button.style.cursor = pending ? "wait" : "";
        return;
      }
      button.disabled = pending;
    }

    function renderTable(table) {
      table = applyDraftCompanyLabels(table);
      tableHead.replaceChildren();
      tableBody.replaceChildren();
      const statusIndex = (table.headers || []).indexOf("同步状态");
      const availableStatuses = [...new Set((table.rows || []).map(values => String(values[statusIndex] || "不可查询")))]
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
        const match = findMatch(table.headers, values, table.company_keys?.[originalIndex] || "");
        const row = document.createElement("tr");
        if (expandedKey === rowKey) row.classList.add("is-selected");

        values.forEach((value, valueIndex) => {
          const td = document.createElement("td");
          if (table.headers[valueIndex] === "公司") {
            const companyCell = document.createElement("div");
            companyCell.className = "company-cell-wrap";
            companyCell.appendChild(renderCompanyCell(value, originalIndex, table.row_uuids?.[originalIndex] || ""));
            const historyToggle = renderHistoryToggle(
              table.company_keys?.[originalIndex] || "", table.history_counts?.[originalIndex] || 1
            );
            if (historyToggle) companyCell.appendChild(historyToggle);
            td.appendChild(companyCell);
          } else if (table.headers[valueIndex] === "岗位") {
            td.appendChild(renderJobCell(value, rowKey, match, table.applied_dates?.[originalIndex] || ""));
          } else if (table.headers[valueIndex] === "同步状态") {
            td.appendChild(renderSiteState(value, table.lastQueries?.[start + pageIndex] || ""));
          } else if (table.headers[valueIndex] === "官网进度") {
            td.appendChild(renderOfficialProgress(value, table.site_urls?.[originalIndex] || ""));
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
          tableBody.appendChild(renderJdRow(visibleColumnCount(table) + 1, match, table.row_uuids?.[originalIndex] || ""));
        }

        const historyKey = normalize(table.company_keys?.[originalIndex] || `record:${table.row_uuids?.[originalIndex] || originalIndex}`);
        const historyCount = table.history_counts?.[originalIndex] || 1;
        if (expandedHistoryKey === historyKey && historyCount > 1) {
          const historyMapKey = Object.keys(table.histories || {}).find(key => normalize(key) === historyKey);
          const history = historyMapKey ? table.histories[historyMapKey] : [];
          const historyRow = document.createElement("tr");
          const historyCell = document.createElement("td");
          historyCell.className = "application-history-cell";
          historyCell.colSpan = visibleColumnCount(table) + 1;
          const panel = document.createElement("section");
          panel.className = "application-history-panel";
          const heading = document.createElement("p");
          heading.className = "application-history-heading";
          heading.textContent = `共 ${historyCount} 条投递记录`;
          const list = document.createElement("div");
          list.className = "application-history-list";
          history.forEach(item => {
            if (item.record_uuid === table.row_uuids?.[originalIndex]) return;
            const historyItem = document.createElement("div");
            historyItem.className = "application-history-item";
            const historyMatch = findMatch(table.headers, [item.company, item.job_title], item.company_key || "");
            const companySpacer = document.createElement("div");
            companySpacer.className = "application-history-spacer";
            historyItem.appendChild(companySpacer);
            historyItem.appendChild(renderJobCell(item.job_title || "未命名岗位", `history:${item.record_uuid}`, historyMatch, item.applied_at || ""));
            const progress = document.createElement("div");
            progress.className = "application-history-progress";
            progress.appendChild(renderOfficialProgress(item.official_progress, table.site_urls?.[originalIndex] || ""));
            historyItem.appendChild(progress);
            if (expandedKey === `history:${item.record_uuid}`) {
              const jd = document.createElement("div");
              jd.className = "application-history-jd";
              jd.appendChild(renderJdPanel(historyMatch, item.record_uuid));
              historyItem.appendChild(jd);
            }
            list.appendChild(historyItem);
          });
          panel.append(heading, list);
          historyCell.appendChild(panel);
          historyRow.appendChild(historyCell);
          tableBody.appendChild(historyRow);
        }
      });
    }

    function renderHistoryToggle(companyKey, count) {
      if (count < 2) return null;
      const key = normalize(companyKey);
      const button = document.createElement("button");
      button.type = "button";
      button.className = "history-toggle";
      button.textContent = expandedHistoryKey === key ? "收起" : `+${count - 1}`;
      button.setAttribute("aria-expanded", String(expandedHistoryKey === key));
      button.setAttribute("aria-label", expandedHistoryKey === key ? "收起投递历史" : `查看 ${count} 条投递历史`);
      button.addEventListener("click", () => {
        expandedHistoryKey = expandedHistoryKey === key ? "" : key;
        renderTable(currentTable);
      });
      return button;
    }

    const COMPANY_LABEL_DRAFTS_KEY = "jat.dashboard.company-label-drafts.v1";

    function readCompanyLabelDrafts() {
      try {
        const drafts = JSON.parse(localStorage.getItem(COMPANY_LABEL_DRAFTS_KEY) || "{}");
        return drafts && typeof drafts === "object" && !Array.isArray(drafts) ? drafts : {};
      } catch (_error) {
        return {};
      }
    }

    function saveCompanyLabelDraft(recordUuid, companyLabel) {
      if (!recordUuid) return;
      const drafts = readCompanyLabelDrafts();
      drafts[recordUuid] = companyLabel;
      try { localStorage.setItem(COMPANY_LABEL_DRAFTS_KEY, JSON.stringify(drafts)); } catch (_error) {}
    }

    function applyDraftCompanyLabels(table) {
      const drafts = readCompanyLabelDrafts();
      if (!Object.keys(drafts).length) return table;
      const companyIndex = (table.headers || []).indexOf("公司");
      if (companyIndex < 0) return table;
      return {
        ...table,
        rows: (table.rows || []).map((row, index) => {
          const draft = drafts[table.row_uuids?.[index]];
          if (typeof draft !== "string" || !draft.trim()) return row;
          const updated = [...row];
          updated[companyIndex] = draft;
          return updated;
        }),
      };
    }

    function columnWeight(header, headers) {
      const weights = {
        "公司": 1.0,
        "岗位": 2.0,
        "城市": 0.9,
        "投递阶段": 1.1,
        "投递日期": 0.9,
        "官网进度": 0.9,
        "同步状态": 1.6,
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
      const needsBrowserRefresh = syncState === "认证失败" || syncState === "需手动更新" || !queryEnabled;
      if (queryEnabled && recordUuid && !needsBrowserRefresh) {
        const query = document.createElement("button");
        query.type = "button";
        query.textContent = ["暂不可查询", "查询失败", "不可查询"].includes(syncState) ? "重试" : "查状态";
        query.title = ["暂不可查询", "查询失败", "不可查询"].includes(syncState) ? "重新查询官网并更新这条投递记录" : "只查询并更新这条投递记录";
        query.addEventListener("click", () => queryRecordStatus(recordUuid, query));
        actions.appendChild(query);
      }
      if (siteUrl && needsBrowserRefresh) {
        const login = document.createElement("button");
        login.type = "button";
        login.textContent = "登录并更新";
        login.title = syncState === "需手动更新"
          ? "在 Chrome 中打开个人投递记录页，重新捕获当前官网响应并更新"
          : "在 Chrome 中打开个人投递记录页；登录后浏览时自动重新采集并更新";
        login.addEventListener("click", () => startLoginCapture(siteUrl, companyKey, login));
        actions.appendChild(login);
      }
      if (recordUuid) {
        const remove = document.createElement("button");
        remove.type = "button";
        remove.className = "delete-record";
        remove.textContent = "删除";
        remove.title = "归档该公司的全部投递记录";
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
      if (!window.confirm(`确定归档${company}的全部投递记录吗？归档后该公司的历史记录也不会继续显示。`)) return;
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
        setStatus(`${company}的投递记录已全部归档。`, "已归档", "is-success");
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
        if (queryState === "不可查询") {
          setStatus("当前不可查询，进度保持原值。请查看本地诊断日志确认原因。", "不可查询", "is-error");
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

    function startLoginCapture(siteUrl, companyKey, buttonEl, intentId = "", companyLabel = "") {
      let parsedUrl;
      try { parsedUrl = new URL(siteUrl); } catch { return; }
      if (parsedUrl.protocol !== "https:") {
        window.open(parsedUrl.href, "_blank", "noopener,noreferrer");
        if (intentId) updateOpportunityIntent(intentId, "需要处理", "投递链接不是安全的 HTTPS 地址，无法启动自动捕获。");
        setApplicationButtonPending(buttonEl, false);
        setStatus("官网已打开；Tracker 自动捕获仅支持 HTTPS，投递后可用插件手动捕获。", "仅打开官网", "is-warning");
        return;
      }
      if (document.documentElement.dataset.jatCaptureExtension !== "connected") {
        window.open(parsedUrl.href, "_blank", "noopener,noreferrer");
        setApplicationButtonPending(buttonEl, false);
        if (intentId) updateOpportunityIntent(intentId, "需要处理", "未检测到 Chrome 扩展；官网已打开，进入个人投递记录页后可用扩展手动捕获。");
        setStatus("已打开官网，但没有检测到 Chrome 扩展。登录并投递后，可从个人投递记录页用扩展手动捕获或重试。", "需要处理", "is-error");
        return;
      }

      const requestId = crypto.randomUUID();
      setApplicationButtonPending(buttonEl, true);
      const timeout = window.setTimeout(() => {
        setApplicationButtonPending(buttonEl, false);
        window.open(parsedUrl.href, "_blank", "noopener,noreferrer");
        if (intentId) updateOpportunityIntent(intentId, "需要处理", "扩展没有响应；确认扩展已启用后重新打开官网。");
        setStatus("扩展没有响应。请确认已启用 Tracker Chrome 扩展后重试。", "需要处理", "is-error");
      }, 8000);
      const onResult = event => {
        if (event.source !== window || event.origin !== window.location.origin) return;
        const result = event.data;
        if (result?.source !== "job-application-tracker-capture-extension"
          || result.type !== "jat:open-site-and-capture-result"
          || result.requestId !== requestId) return;
        window.clearTimeout(timeout);
        window.removeEventListener("message", onResult);
        setApplicationButtonPending(buttonEl, false);
        if (result.ok) {
          if (result.siteIdentityStatus === "conflict") {
            const detail = result.siteIdentityMessage || "官网已打开，但 Tracker 识别到的网址与当前机会不一致；自动写入已暂停。你仍可继续投递，核对后可用扩展手动捕获。";
            updateOpportunityIntent(intentId, "需要处理", detail, result.tabId);
            setStatus(detail, "需要处理", "is-warning");
          } else if (result.captureReady === false) {
            const detail = result.siteIdentityMessage ? `${result.siteIdentityMessage}扩展捕获脚本未启动；可登录后用插件手动捕获。` : "官网已打开，但扩展捕获脚本未启动；可先登录，随后用插件手动捕获。";
            updateOpportunityIntent(intentId, "需要处理", detail, result.tabId);
            setStatus(detail, "需要处理", "is-warning");
          } else {
            const detail = result.siteIdentityMessage ? `${result.siteIdentityMessage}登录投递后进入个人记录页，Tracker 会继续尝试同步。` : "官网已打开并开始后台尝试；登录投递后进入个人记录页，Tracker 会继续同步。";
            updateOpportunityIntent(intentId, "待确认", detail, result.tabId);
            setStatus(detail, "待确认", result.siteIdentityStatus === "recognized" ? "is-success" : "is-warning");
          }
        } else {
          window.open(parsedUrl.href, "_blank", "noopener,noreferrer");
          if (intentId) updateOpportunityIntent(intentId, "需要处理", result.error || "扩展无法启动自动捕获。");
          setStatus(`官网已打开，但自动捕获未启动：${result.error || "请确认扩展已启用"}。投递后可从个人记录页使用扩展手动捕获。`, "仅打开官网", "is-warning");
        }
      };
      window.addEventListener("message", onResult);
      window.postMessage({
        source: "job-application-tracker-dashboard",
        type: "jat:open-site-and-capture",
        requestId,
        siteUrl: parsedUrl.href,
        company: companyKey,
        companyLabel,
        intentId,
      }, window.location.origin);
    }

    window.addEventListener("message", event => {
      if (event.source !== window || event.origin !== window.location.origin) return;
      const result = event.data;
      if (result?.source !== "job-application-tracker-capture-extension"
        || result.type !== "jat:auto-capture-finished") return;
      if (result.uploaded) {
        const proposedState = result.status || (result.ok ? "已记录" : "需要处理");
        updateOpportunityIntent(result.intentId, proposedState, result.message || "官网捕获流程已完成。", result.tabId).then(saved => loadProgressTable().then(() => {
          loadOpportunities();
          const state = saved?.status || proposedState;
          setStatus(saved?.detail || result.message || "官网信息已采集。", state, state === "已记录" ? "is-success" : state === "待确认" ? "" : "is-error");
        })).catch(() => setStatus("官网采集已结束；读取投递表失败，请稍后重试。", "需要处理", "is-error"));
      } else if (!result.ok) {
        updateOpportunityIntent(result.intentId, "需要处理", result.message || "自动采集未完成。", result.tabId);
        setStatus(result.message || "自动采集暂时无法提交，请确认本地助手是否运行。", "提交失败", "is-error");
      } else {
        updateOpportunityIntent(result.intentId, result.status || "待确认", result.message || "正在验证官网记录。", result.tabId);
        setStatus(result.message || "已采集官网信息，正在尝试更新投递进度。", "采集中", "");
      }
    });

    async function updateOpportunityIntent(intentId, state, detail, tabId = null) {
      if (!intentId) return null;
      try {
        const response = await fetch("/api/job-catalog/intents/update", {method:"POST", headers:{"content-type":"application/json"}, body:JSON.stringify({intent_id:intentId,status:state,detail,tab_id:tabId})});
        const result = await response.json();
        return result.ok ? result : null;
      } catch { return null; }
    }

    function renderSiteState(value, lastQuery) {
      const wrap = document.createElement("div");
      wrap.className = "site-state";
      const label = document.createElement("span");
      label.className = "site-state-label";
      if (value === "可查询") label.classList.add("is-queryable");
      if (value === "不可查询") label.classList.add("is-failed");
      label.textContent = value || "不可查询";
      wrap.appendChild(label);
      if (lastQuery) {
        const detail = document.createElement("span");
        detail.className = "site-state-detail";
        detail.textContent = `更新于 ${lastQuery}`;
        wrap.appendChild(detail);
      }
      return wrap;
    }

    function renderOfficialProgress(value, siteUrl) {
      if (value !== "官网查看") {
        const text = document.createElement("span");
        text.textContent = value;
        if (value) text.title = value;
        return text;
      }
      const link = document.createElement("a");
      link.textContent = "官网查看";
      try {
        const target = new URL(siteUrl);
        if (target.protocol !== "https:") throw new Error("unsupported protocol");
        link.href = target.href;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
      } catch {
        link.removeAttribute("href");
        link.title = "请先使用“登录并更新”打开官网个人投递页";
      }
      return link;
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

    function renderCompanyCell(value, rowIndex, recordUuid) {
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
        updateCompanyLabel(rowIndex, recordUuid, next, input);
      });
      return input;
    }

    async function updateCompanyLabel(rowIndex, recordUuid, companyLabel, input) {
      input.disabled = true;
      try {
        const response = await fetch("/api/table/company", {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ row_index: rowIndex, record_uuid: recordUuid, company_label: companyLabel }),
        });
        const result = await response.json();
        if (!result.ok) throw new Error(result.error || "保存失败");
        saveCompanyLabelDraft(currentTable.row_uuids?.[rowIndex], companyLabel);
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

    function renderJobCell(value, rowKey, match, appliedAt = "") {
      const wrap = document.createElement("div");
      wrap.className = "job-cell";
      const title = document.createElement("span");
      title.className = "job-title";
      title.textContent = value;
      title.title = value;

      const content = document.createElement("div");
      content.className = "job-cell-content";
      content.appendChild(title);
      const appliedDate = String(appliedAt || "").match(/^(\\d{4}-\\d{2}-\\d{2})/);
      if (appliedDate) {
        const dateTag = document.createElement("span");
        dateTag.className = "job-date-tag";
        dateTag.textContent = `投递于 ${appliedDate[1]}`;
        content.appendChild(dateTag);
      }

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
      wrap.appendChild(content);
      return wrap;
    }

    function renderJdRow(colSpan, match, recordUuid) {
      const row = document.createElement("tr");
      const cell = document.createElement("td");
      cell.className = "jd-panel-cell";
      cell.colSpan = colSpan;
      cell.appendChild(renderJdPanel(match, recordUuid));
      row.appendChild(cell);
      return row;
    }

    function renderJdPanel(match, recordUuid) {
      const panel = document.createElement("section");
      panel.className = "jd-panel";

      if (!match) {
        const empty = document.createElement("p");
        empty.className = "jd-text";
        empty.textContent = jdMatches.length
          ? "暂无该岗位的 JD 匹配结果。"
          : "暂无 JD 匹配数据。可以上传官网岗位列表 JSON，按岗位名称匹配并解析 JD。";
        panel.appendChild(empty);
        panel.appendChild(renderJdUpload(recordUuid));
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
        panel.appendChild(renderJdUpload(recordUuid));
        return panel;
      }

      if (match.status === "ambiguous") {
        const status = document.createElement("p");
        status.className = "jd-text";
        status.textContent = "找到多个相近岗位，暂时无法确认匹配结果。";
        panel.appendChild(status);
        panel.appendChild(renderJdUpload(recordUuid));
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
      panel.appendChild(renderJdUpload(recordUuid));

      return panel;
    }

    function renderJdUpload(recordUuid) {
      const wrap = document.createElement("div");
      wrap.className = "jd-upload";
      const actions = document.createElement("div");
      actions.className = "jd-upload-actions";
      const openButton = document.createElement("button");
      openButton.type = "button";
      openButton.textContent = "手动上传 JD";
      const hint = document.createElement("p");
      hint.className = "jd-upload-hint";
      hint.textContent = "粘贴岗位JD；自动识别当前投递岗位并解析内容。";
      const editor = document.createElement("div");
      editor.className = "jd-upload-editor";
      editor.hidden = true;
      const textarea = document.createElement("textarea");
      textarea.maxLength = 100_000;
      textarea.setAttribute("aria-label", "粘贴岗位信息");
      textarea.placeholder = "请粘贴岗位信息，可包含公司、岗位名称、职责和任职要求……";
      const parseButton = document.createElement("button");
      parseButton.type = "button";
      parseButton.textContent = "解析并保存";
      const status = document.createElement("p");
      status.className = "jd-upload-status";
      status.setAttribute("aria-live", "polite");
      openButton.addEventListener("click", () => {
        editor.hidden = !editor.hidden;
        openButton.setAttribute("aria-expanded", String(!editor.hidden));
        if (!editor.hidden) textarea.focus();
      });
      parseButton.addEventListener("click", async () => {
        const text = textarea.value.trim();
        if (!text) {
          status.textContent = "请先粘贴岗位信息。";
          return;
        }
        try {
          parseButton.disabled = true;
          status.textContent = "正在识别岗位并解析 JD…";
          const response = await fetch("/api/jd/manual-upload", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ record_uuid: recordUuid, text }),
          });
          const result = await response.json();
          if (!result.ok) throw new Error(result.error || "岗位解析失败");
          jdMatches = result.jd_matches?.matches || [];
          currentTable = result.table || currentTable;
          renderTable(currentTable);
          renderOpportunities();
          setStatus("JD 已匹配并保存。", "已保存", "is-success");
        } catch (error) {
          status.textContent = error.message || "解析失败，请检查内容后重试。";
        } finally {
          parseButton.disabled = false;
        }
      });
      actions.append(openButton, hint);
      editor.append(textarea, parseButton, status);
      wrap.append(actions, editor);
      return wrap;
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

    function findMatch(headers, values, companyKey = "") {
      const company = valueByHeader(headers, values, "公司");
      const title = valueByHeader(headers, values, "岗位");
      const displayKey = normalize(`${company}|${title}`);
      const stableKey = normalize(`${companyKey}|${title}`);
      return jdMatches.find(match => normalize(`${match.company || ""}|${match.applied_title}`) === stableKey)
        || jdMatches.find(match => normalize(`${match.company_label || ""}|${match.applied_title}`) === displayKey)
        || jdMatches.find(match => normalize(`${match.company_label || match.company}|${match.matched_title || ""}`) === displayKey);
    }

    function valueByHeader(headers, values, name) {
      const index = headers.indexOf(name);
      return index >= 0 ? values[index] || "" : "";
    }

    function visibleColumnCount(table) {
      return (table.headers || []).filter(header => !(table.headers.includes("同步状态") && table.headers.includes("上次查询") && header === "上次查询")).length;
    }

    function visibleTable(table) {
      const headers = table.headers || [];
      const combinesSiteState = headers.includes("同步状态") && headers.includes("上次查询");
      const lastQueryIndex = headers.indexOf("上次查询");
      const syncStatusIndex = headers.indexOf("同步状态");
      const sourceRows = table.rows || [];
      const rowIndexes = sourceRows
        .map((values, index) => ({ values, index }))
        .filter(({ values }) => !activeSyncStatus || syncStatusIndex < 0 || String(values[syncStatusIndex] || "不可查询") === activeSyncStatus)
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
    progressTab.addEventListener("click", () => {
      showTab("progress");
      loadProgressTable().catch(error => setStatus(error.message || "投递进度刷新失败", "刷新失败", "is-error"));
    });
    opportunitiesTab.addEventListener("click", () => showTab("opportunities"));
    resumeTab.addEventListener("click", () => showTab("resume"));
    capturePreviewTab.addEventListener("click", () => showTab("capture-preview"));
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) stopApplicationEvents();
      else if (activeDashboardTab === "opportunities") startApplicationEvents();
      else if (activeDashboardTab === "progress") {
        loadProgressTable().catch(error => setStatus(error.message || "投递进度刷新失败", "刷新失败", "is-error"));
      }
    });
    refreshCapturePreviewButton.addEventListener("click", loadCapturePreview);
    opportunitySearch.addEventListener("input", () => {
      opportunityPage = 1;
      renderOpportunities();
    });
    opportunityIndustry.addEventListener("change", () => { opportunityPage = 1; renderOpportunities(); });
    manageIndustryCategories.addEventListener("click", openIndustryMappingDialog);
    document.querySelector("#closeIndustryMapping").addEventListener("click", () => industryMappingDialog.close());
    saveIndustryMappings.addEventListener("click", saveIndustryCategoryMappings);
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
    async function loadResumeSkills() {
      const response = await fetch("/api/resume/skills"); const result = await response.json();
      const selectedSkillIds = new Set(Array.from(resumeSkillSelect.selectedOptions, option => option.value));
      resumeSkills = result.skills || []; resumeSkillSelect.replaceChildren();
      resumeSkillHelp.hidden = true;
      resumeSkillSelect.hidden = resumeSkills.length === 0;
      resumeSkillSelect.closest("label").hidden = resumeSkills.length === 0;
      resumeSkillDefault.hidden = false;
      if (resumeSkills.length) resumeSkillSelect.size = Math.min(4, Math.max(1, resumeSkills.length));
      for (const skill of resumeSkills) resumeSkillSelect.add(new Option(skill.name, skill.id));
      for (const option of resumeSkillSelect.options) option.selected = selectedSkillIds.has(option.value);
      updateAnalysisModeLabel();
      resumeSkillList.replaceChildren();
      for (const skill of resumeSkills) {
        const row = document.createElement("div"); row.className = "skill-item";
        const label = document.createElement("span"); label.textContent = `${skill.name} · Markdown`; row.appendChild(label);
        const view = renderSmallButton("查看", () => { resumeSkillHelp.textContent = skill.content; resumeSkillHelp.hidden = false; }); row.appendChild(view);
        const remove = renderSmallButton("移除", async () => { const r = await fetch("/api/resume/skills/delete", {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id:skill.id})}); const d = await r.json(); if (!d.ok) throw new Error(d.error); await loadResumeSkills(); }); row.appendChild(remove);
        resumeSkillList.appendChild(row);
      }
    }
    importSkillButton.addEventListener("click", () => skillFile.click());
    skillFile.addEventListener("change", async () => {
      const file = skillFile.files?.[0]; if (!file) return;
      const content = await file.text(); const name = file.name.replace(/\.md$/i, "");
      const result = await fetch("/api/resume/skills", {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({name,content})}).then(r=>r.json());
      if (!result.ok) { setStatus(result.error, "失败", "is-error"); return; }
      await loadResumeSkills();
      setStatus("Skill 已导入", "已保存", "is-success"); skillFile.value = "";
    });
    syncJobCatalogButton.addEventListener("click", syncJobCatalog);
    resumeCategorySelect.addEventListener("change", () => {
      activeCategoryId = resumeCategorySelect.value;
      activeAnchorId = ""; activeCommentId = "";
      renderCachedAdvice();
    });
    resumeSkillSelect.addEventListener("change", updateAnalysisModeLabel);
    resumeThinkingMode.addEventListener("change", () => {
      try { localStorage.setItem("resumeThinkingMode", resumeThinkingMode.value); } catch (_) {}
    });
    analysisModeSummary.addEventListener("click", () => {
      const expanded = analysisModeSummary.getAttribute("aria-expanded") === "true";
      analysisModeSummary.setAttribute("aria-expanded", String(!expanded));
      analysisModePopover.hidden = expanded;
      if (expanded) resumeSkillHelp.hidden = true;
    });
    document.addEventListener("click", event => {
      if (!event.target.closest(".analysis-mode-control")) {
        analysisModeSummary.setAttribute("aria-expanded", "false");
        analysisModePopover.hidden = true;
        resumeSkillHelp.hidden = true;
      }
      if (!event.target.closest(".resume-export-control")) {
        exportResumeButton.setAttribute("aria-expanded", "false");
        resumeExportMenu.hidden = true;
      }
    });
    document.addEventListener("keydown", event => {
      if (event.key === "Escape") {
        analysisModeSummary.setAttribute("aria-expanded", "false");
        analysisModePopover.hidden = true;
        resumeSkillHelp.hidden = true;
        exportResumeButton.setAttribute("aria-expanded", "false");
        resumeExportMenu.hidden = true;
      }
    });
    uploadResumeButton.addEventListener("click", () => {
      resumeFile.click();
    });
    generateAdviceButton.addEventListener("click", generateAdvice);
    localChecksButton.addEventListener("click", runLocalChecks);
    cancelAdviceButton.addEventListener("click", () => activeResumeAnalysisController?.abort());
    deleteResumeButton.addEventListener("click", () => {
      uploadedResumeText = "";
      currentResumeMarkdown = "";
      originalResumeDocxBase64 = "";
      originalResumeFormat = "md";
      wordRewriteOperations = [];
      currentResumeAnnotationMap = null;
      currentResumeByAnchor = {};
      resumeUndo = [];
      adviceCache = {};
      resumeFile.value = "";
      resumeFileName.textContent = "未选择文件";
      resumeFileName.title = "未选择简历";
      resumeSourceEditor.hidden = true;
      adviceOutput.replaceChildren();
      setStatus("已删除", "已删除", "is-success");
    });
    resumeFile.addEventListener("change", async () => {
      const file = resumeFile.files && resumeFile.files[0];
      if (!file) return;
      uploadResumeButton.disabled = true;
      setStatus("正在读取简历……", "读取中", "");
      try {
        if (file.size > 10 * 1024 * 1024) throw new Error("简历文件不能超过 10 MB。");
        const contentBase64 = await fileToBase64(file);
        const response = await fetch("/api/resume/import", {
          method: "POST",
          headers: {"content-type": "application/json"},
          body: JSON.stringify({filename: file.name, content_base64: contentBase64}),
        });
        const result = await readJsonResponse(response, "简历读取失败");
        if (!response.ok || !result.ok) throw new Error(result.error || "简历读取失败");
        uploadedResumeText = result.markdown;
        currentResumeMarkdown = result.markdown;
        originalResumeDocxBase64 = result.source_docx_base64 || "";
        originalResumeFormat = result.source_format || "md";
        wordRewriteOperations = [];
        currentResumeAnnotationMap = null;
        currentResumeByAnchor = {};
        resumeUndo = [];
        adviceCache = {};
        adviceOutput.replaceChildren();
        resumeFileName.textContent = file.name;
        resumeFileName.title = file.name;
        setStatus(`上传完成，已读取 ${file.name}`, "已读取", "is-success");
      } catch (error) {
        resumeFile.value = "";
        setStatus(error.message || "简历读取失败", "读取失败", "is-error");
      } finally {
        uploadResumeButton.disabled = false;
      }
    });
    editResumeMarkdownButton.addEventListener("click", () => {
      if (!currentResumeMarkdown && uploadedResumeText) currentResumeMarkdown = uploadedResumeText;
      resumeSourceTextarea.value = currentResumeMarkdown;
      resumeSourceEditor.hidden = false;
      resumeSourceTextarea.focus();
    });
    cancelResumeMarkdownButton.addEventListener("click", () => { resumeSourceEditor.hidden = true; });
    saveResumeMarkdownButton.addEventListener("click", () => {
      const updated = resumeSourceTextarea.value;
      if (updated === currentResumeMarkdown) { resumeSourceEditor.hidden = true; return; }
      if (originalResumeDocxBase64) wordRewriteOperations.push({type: "manual", before: currentResumeMarkdown, after: updated});
      currentResumeMarkdown = uploadedResumeText = updated;
      resumeUndo = [];
      for (const cached of Object.values(adviceCache)) {
        cached.advice.source_markdown = updated;
        for (const comment of cached.advice.comments || []) if (comment.status === "pending") comment.status = "stale";
      }
      resumeSourceEditor.hidden = true;
      const cached = adviceCache[activeCategoryId]; if (cached) renderAdvice(cached.advice);
      setStatus("简历文本已更新，请重新分析后再应用建议。", "需重新分析", "is-warning");
    });
    exportResumeButton.addEventListener("click", () => {
      const expanded = exportResumeButton.getAttribute("aria-expanded") === "true";
      exportResumeButton.setAttribute("aria-expanded", String(!expanded));
      resumeExportMenu.hidden = expanded;
      if (!expanded) resumeExportMenu.querySelector("[data-export-format]")?.focus();
    });
    resumeExportMenu.addEventListener("click", event => {
      const option = event.target.closest("[data-export-format]");
      if (option) exportResume(option.dataset.exportFormat);
    });
    async function exportResume(outputFormat) {
      if (!currentResumeMarkdown) { setStatus("请先上传简历。", "待上传", "is-warning"); return; }
      const labels = {doc: "Word 97-2003", docx: "Word", md: "Markdown", pdf: "PDF"};
      const label = labels[outputFormat] || "简历";
      exportResumeButton.setAttribute("aria-expanded", "false");
      resumeExportMenu.hidden = true;
      exportResumeButton.disabled = true;
      for (const option of resumeExportMenu.querySelectorAll("button")) option.disabled = true;
      try {
        const preservingLayout = originalResumeDocxBase64 && outputFormat !== "md";
        setStatus(preservingLayout ? `正在保留原排版并生成 ${label}……` : `正在生成 ${label} 简历……`, "导出中", "");
        const response = await fetch("/api/resume/export", {
          method: "POST",
          headers: {"content-type": "application/json"},
          body: JSON.stringify({
            output_format: outputFormat,
            resume_text: currentResumeMarkdown,
            source_format: originalResumeFormat,
            source_docx_base64: originalResumeDocxBase64,
            rewrite_operations: wordRewriteOperations,
          }),
        });
        const result = await readJsonResponse(response, `${label} 导出失败`);
        if (!response.ok || !result.ok) throw new Error(result.error || `${label} 导出失败`);
        const blob = base64ToBlob(result.content_base64, result.mime_type || "application/octet-stream");
        const extension = result.extension || `.${outputFormat}`;
        downloadBlob(blob, `${(resumeFileName.textContent || "简历").replace(/\.[^.]+$/, "")}${extension}`);
        setStatus(preservingLayout ? `${label} 简历已保留原排版并导出。` : `${label} 简历已导出到本地。`, "已导出", "is-success");
      } catch (error) {
        setStatus(error.message || `${label} 导出失败`, "导出失败", "is-error");
      } finally {
        exportResumeButton.disabled = false;
        for (const option of resumeExportMenu.querySelectorAll("button")) option.disabled = false;
      }
    }
    clearLegacyAdviceCache();
    loadResumeSkills().catch(error => setStatus(error.message, "失败", "is-error"));
    loadDashboard().catch(error => {
      setStatus(error.message, "失败", "is-error");
    });
  </script>
</body>
</html>
"""
