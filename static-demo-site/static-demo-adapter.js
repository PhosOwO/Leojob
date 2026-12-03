/* Browser-only adapter for the existing Dashboard UI. No request reaches a server. */
(() => {
  "use strict";
  const data = window.DEMO_DATA;
  const storageKey = "jat.static-dashboard-demo.v3";
  // The demo has its own compact, guided capture flow; suppress the production
  // seven-step onboarding modal so it does not cover the embedded browser.
  try { localStorage.setItem("jat.helpGuide.completed.v1", "true"); } catch (_) {}
  const originalFetch = window.fetch.bind(window);
  const conversationId = "static-demo-conversation";
  let runSequence = 0;

  const resumeMarkdown = [
    `# ${data.candidate.name}｜Java 后端 / AI 应用开发`,
    "zhiyuan.lin@example.com | 000-0000-0000（演示占位） | 杭州 / 上海 / 深圳",
    "",
    "## 求职摘要",
    data.candidate.summary,
    "",
    "## 教育经历",
    `### ${data.candidate.school}｜软件工程｜本科｜2023.09–2027.06`,
    `- GPA ${data.candidate.gpa}；专业排名 ${data.candidate.rank}。`,
    `- 相关课程：${data.candidate.education.join("、")}。`,
    "",
    "## 实习经历",
    "### 云栈科技（虚构）｜后端开发实习生｜2025.07–2025.12",
    ...data.candidate.internship.map(line => `- ${line}`),
    "",
    "## 项目经历",
    ...data.candidate.projects.flatMap(project => [
      `### ${project.name}｜${project.role}｜${project.date}`,
      ...project.bullets.map(line => `- ${line}`),
      "",
    ]),
    "## 专业技能",
    `- ${data.candidate.skills.join("、")}。`,
    "",
  ].join("\n");

  // Make the fictional, professionally written baseline resume available in the
  // existing Resume Studio on first open. Never replace a visitor's edits.
  try {
    const docsKey = "jat.resumeStudio.docs.v2";
    const savedDocs = JSON.parse(localStorage.getItem(docsKey) || "null");
    if (!savedDocs || !Array.isArray(savedDocs.items) || !savedDocs.items.length) {
      localStorage.setItem(docsKey, JSON.stringify({
        activeId: "static-demo-resume-v1",
        items: [{
          id: "static-demo-resume-v1",
          version: 3,
          name: `${data.candidate.name}_2027届校招简历`,
          markdown: resumeMarkdown,
          settings: {template: "classic"},
          pictures: [],
          updatedAt: "2026-11-28T10:00:00+08:00",
        }],
      }));
    }
  } catch (_) { /* Keep the demo usable when browser storage is unavailable. */ }

  function loadState() {
    const defaults = {version:1, favorites:{}, marks:{}, intents:{}, appStatuses:{}, capturedApplications:[], pendingCaptures:[], deleted:[], skills:[], profile:null};
    try {
      const value = JSON.parse(localStorage.getItem(storageKey) || "null");
      if (value && value.version === 1 && typeof value === "object") {
        return {
          ...defaults,
          ...value,
          favorites: value.favorites && typeof value.favorites === "object" ? value.favorites : {},
          marks: value.marks && typeof value.marks === "object" ? value.marks : {},
          intents: value.intents && typeof value.intents === "object" ? value.intents : {},
          appStatuses: value.appStatuses && typeof value.appStatuses === "object" ? value.appStatuses : {},
          capturedApplications: Array.isArray(value.capturedApplications) ? value.capturedApplications : [],
          pendingCaptures: Array.isArray(value.pendingCaptures) ? value.pendingCaptures : [],
          deleted: Array.isArray(value.deleted) ? value.deleted : [],
          skills: Array.isArray(value.skills) ? value.skills : [],
        };
      }
    } catch (_) { /* Keep the demonstration usable with storage disabled. */ }
    return defaults;
  }
  let state = loadState();
  function saveState() { try { localStorage.setItem(storageKey, JSON.stringify(state)); } catch (_) {} }
  function company(id) { return data.companies.find(item => item.id === id); }
  function appCompany(app) { return data.companies.find(item => item.id === app.companyId); }
  function statusFor(app) { return state.appStatuses[app.id] || app.status; }
  function allApplications() {
    return [...data.applications, ...state.capturedApplications].filter(app => !state.deleted.includes(app.id));
  }
  function json(body, status=200) { return new Response(JSON.stringify(body), {status, headers:{"Content-Type":"application/json; charset=utf-8", "Cache-Control":"no-store"}}); }
  async function bodyOf(init) {
    try { return init?.body ? JSON.parse(init.body) : {}; } catch (_) { return {}; }
  }
  function tableData() {
    const apps = allApplications();
    const headers = ["公司", "岗位", "官网进度", "上次查询", "同步状态"];
    const companyUuids = apps.map(app => `demo-${app.companyId}`);
    const histories = {};
    apps.forEach((app, index) => {
      const item = appCompany(app);
      histories[companyUuids[index]] = [{company:item.alias, job_title:item.role, official_progress:statusFor(app), applied_at:app.date, record_uuid:app.id, company_key:item.id}];
    });
    const table = {
      exists:true, sheet:"applications", headers,
      rows:apps.map(app => { const item=appCompany(app); return [item.alias,item.role,statusFor(app),app.updated,"演示样例"]; }),
      site_urls:apps.map(() => ""), company_keys:apps.map(app => app.companyId), company_uuids:companyUuids,
      row_uuids:apps.map(app => app.id), applied_dates:apps.map(app => app.date),
      query_enabled:apps.map(() => false), history_counts:apps.map(() => 1), histories,
    };
    const matches = apps.map(app => {
      const item=appCompany(app), jd=data.jds.find(entry=>entry.jobId===item.jobId);
      return {status:"matched_exact",company:item.id,company_label:item.alias,applied_title:item.role,matched_title:item.role,
        description:jd?.intro || item.jobSummary,
        responsibilities:jd?.responsibilities.join("；") || item.jobSummary,
        requirements:jd?.requirements.join("；") || "熟悉至少一种开发语言；具备数据结构、接口设计和软件开发基础。",
        bonus:"有相关课程项目或实践者优先。",location:`${item.city}（样例地点）`,project:"2026 秋招演示",job_url:""};
    });
    return {ok:true,table,jd_matches:{exists:true,matches}};
  }
  function catalogRows() {
    // The company overview is a fixed fictional catalogue. Application-record
    // deletions in local demo state must never remove these sample companies.
    return data.companies.filter(item=>item.opportunityVisible!==false).map(item=>{
      const app=allApplications().find(entry=>entry.companyId===item.id);
      return {id:item.jobId,company:item.alias,job:item.role,industry:item.sector,industry_source:item.sector,industry_key:item.sector.replace(/\s/g,""),
        location:`${item.city}（样例）`,referral:"",type:"2027 校招样例",note:"虚构岗位，不代表当前招聘；点击后进入内嵌捕获体验",open_date:"2026 秋招样例",apply_url:item.id==="co-cat"?`${location.origin}${location.pathname}`:"",active:true,
        company_group_key:item.id,company_display_name:item.alias,mark:state.marks[item.id] || (item.status==="暂不考虑"?"不投":""),
        is_favorite:Object.hasOwn(state.favorites,item.id)?state.favorites[item.id]:item.favorite,applied:Boolean(app)||Boolean(state.intents[item.id]),
        application_linked:Boolean(app),application_company_matches:app?[item.alias]:[],intent:state.intents[item.id]||null,raw:{recordId:item.jobId}};
    });
  }
  function catalog() { return {configured:true,exists:true,rows:catalogRows(),synced_at:"2026-11-28T10:00:00+08:00",sync_count:1}; }
  function categories() {
    const groups=[
      ["backend","后端开发","Java 服务端、数据库和系统研发岗位",["job-goose-backend","job-cat-cloud","job-kangaroo-fulfillment"]],
      ["ai_full_stack","AI 应用开发","检索增强生成与 AI 应用工程岗位",["job-universe-ai"]],
    ];
    return groups.map(([id,label,summary,jobIds])=>({id,label,summary,common_requirements:id==="ai_full_stack"?["Python","RAG","离线评测"]:["Java","API 开发","数据库"],representative_job_keys:jobIds.slice(0,1),job_keys:jobIds.map(jobId=>{const item=data.companies.find(row=>row.jobId===jobId);return item?`${item.id}|${item.role}`:"";}).filter(Boolean)}));
  }
  function conversation() {
    const now="2026-11-28T10:00:00+08:00";
    return {ok:true,conversation:{conversation_id:conversationId,created_at:now,updated_at:now,message_count:0},messages:[],context:{revision:0,entries:[]},conversations:[{conversation_id:conversationId,created_at:now,updated_at:now,message_count:0,preview:"",corrupt:false}],tasks:[],pending_approvals:[]};
  }
  function answer(prompt) {
    const text=String(prompt||"");
    if (/狗厂|待确认|为什么.*更新/.test(text)) return data.assistantAnswers.dog;
    if (/宇宙厂|AI 应用|AI岗位|简历/.test(text)) return data.assistantAnswers.universe;
    if (/捕获|扩展|官网/.test(text)) return data.assistantAnswers.capture;
    if (/岗位|机会|推荐|职位/.test(text)) return "当前岗位机会样例包括鹅厂、宇宙厂、猫厂、袋鼠厂和花厂，覆盖后端、AI 应用、云平台、履约和云服务方向。岗位内容为虚构样例。";
    return data.assistantAnswers.progress;
  }
  function agentStream(conversationIdValue,prompt) {
    const reply=answer(prompt), runId=`static-run-${++runSequence}`, taskId=`static-task-${runSequence}`, toolId=`static-tool-${runSequence}`;
    const toolName=/岗位|机会|推荐|职位/.test(prompt)?"jobs_recommend":"applications_search";
    const plan=toolName==="jobs_recommend"?["recommend_jobs","read_recommended_job_detail","summarize_verified_results"]:["search_applications","summarize_verified_records"];
    const fields=[{type:"run.started"},{type:"plan.updated",plan_steps:plan.map(step_id=>({step_id}))},...plan.map(step_id=>({type:"task.step",step_id,step_state:"completed"})),{type:"tool.started",tool_name:toolName,tool_call_id:toolId},{type:"tool.completed",tool_name:toolName,tool_call_id:toolId},{type:"assistant.delta",text:reply},{type:"assistant.message",text:reply},{type:"run.completed"}];
    const frames=fields.map((field,index)=>`event: agent\ndata: ${JSON.stringify({schema_version:1,conversation_id:conversationIdValue||conversationId,run_id:runId,task_id:taskId,seq:index+1,event_id:`${runId}:${index+1}`,...field})}\n\n`).join("");
    return new Response(frames,{status:200,headers:{"Content-Type":"text/event-stream; charset=utf-8","Cache-Control":"no-cache"}});
  }
  function advice(categoryId) {
    let quote, title, suggested, evidence, summary, categoryLabel;
    if(categoryId==="ai_full_stack"){
      categoryLabel="AI 应用开发";quote="使用 Python、FastAPI 和向量检索搭建面向课程资料的问答原型，整理 120 篇公开课程文档并实现引用片段展示。";
      title="补充 RAG 原型的验证方法";suggested="使用 Python、FastAPI 和向量检索搭建课程资料问答原型，整理 120 篇公开文档并展示引用片段；通过 50 条人工问题集离线验证召回效果。该项目未实现生产部署、权限体系和在线评测。";
      evidence="课程资料 RAG 原型与 50 条人工整理的问题集。";summary="已有 AI 应用原型和离线评测证据，但还需如实说明生产化能力差距。";
    } else if(categoryId==="search_platform"){
      categoryLabel="搜索应用研发";quote="排查列表接口慢查询，为高频过滤字段补充联合索引并调整分页查询；在团队 staging 数据集和固定压测脚本下，接口 P95 从约 480ms 降至约 310ms。";
      title="突出可迁移的查询优化能力";suggested="排查列表接口慢查询，为高频过滤字段补充联合索引并调整分页查询；在团队 staging 数据集和固定压测脚本下，接口 P95 从约 480ms 降至约 310ms。该经验可迁移到查询链路优化，但不等同于倒排索引或排序系统经验。";
      evidence="有数据库查询优化和接口性能验证经历；没有搜索索引项目证据。";summary="后端查询优化经验可以迁移，搜索索引和排序经验仍是明确差距。";
    } else {
      categoryLabel="后端开发";quote="排查列表接口慢查询，为高频过滤字段补充联合索引并调整分页查询；在团队 staging 数据集和固定压测脚本下，接口 P95 从约 480ms 降至约 310ms。";
      title="把性能优化的验证条件写具体";suggested="排查列表接口慢查询，为高频过滤条件补充联合索引并调整分页查询；在团队 staging 数据集和固定压测脚本下，接口 P95 从约 480ms 降至约 310ms。面试时可说明测试规模和结果适用范围。";
      evidence="实习中完成联合索引调整，并在固定压测场景比较 P95。";summary="后端岗位匹配度较高；把负责范围和验证条件写清楚会更有说服力。";
    }
    const comment={id:`static-comment-${categoryId}`,anchor_id:"resume-experience",target_quote:quote,type:"edit",priority:"must",status:"pending",title,summary,reason:summary,actions:["说明负责动作","补充验证范围"],rewrite:{original:quote,suggested},details:{jd_evidence:[categoryLabel],resume_evidence:[evidence],risk:"仅保留虚构样例中已有的事实。"}};
    return {category_id:categoryId,category_label:categoryLabel,review_summary:summary,delivery_decision:{decision:"recommend_apply",label:"建议投递",reason:"已有相关项目实践，同时应如实说明差距。"},resume_version:{suggested_name:`${categoryLabel}简历`,positioning:categoryLabel,reason:summary},sections:[{anchor_id:"resume-experience",kind:"internship_project",title:"实习经历与项目经历",raw_text:quote,baseline_text:quote,current_text:quote,comment_count:1}],comments:[comment],source_markdown:resumeMarkdown};
  }
  function profileData() {
    return {basic:{name:data.candidate.name,email:"zhiyuan.lin@example.com",phone:"000-0000-0000",city:"杭州"},job_intent:{target_role:"Java 后端开发 / AI 应用开发",preferred_location:"杭州、上海、深圳",employment_type:"全职校招"},education:[{start_date:"2023.09",end_date:"2027.06",education_level:"本科",degree:"学士",school:data.candidate.school,major:"软件工程",gpa:data.candidate.gpa,major_rank:data.candidate.rank}],experience:[{start_date:"2025.07",end_date:"2025.12",work_type:"实习",company:"云栈科技（虚构）",role:"后端开发实习生",location:"杭州（样例）",summary:data.candidate.internship.join("\n")}],internships:[],projects:data.candidate.projects.map(item=>({start_date:item.date,role:item.role,name:item.name,summary:item.bullets.join("\n"),responsibility:item.bullets.join("\n")})),skills:data.candidate.skills.map(text=>({category:"技术",text}))};
  }
  async function routeApi(path, method, init) {
    const route=path.split("?")[0];
    const payload=method==="POST"?await bodyOf(init):{};
    if(method==="GET"){
      if(route==="/api/table")return json(tableData());
      if(route==="/api/job-catalog"||route==="/api/opportunities")return json({ok:true,catalog:catalog(),opportunities:catalog(),event_cursor:0});
      if(route==="/api/jd/categories")return json({ok:true,categories:categories()});
      if(route==="/api/resume/skills")return json({ok:true,skills:state.skills});
      if(route==="/api/capture-preview")return json({ok:true,captures:[]});
      if(route==="/api/config")return json({ok:true,database:"静态演示（浏览器本地状态）"});
      if(route==="/api/settings")return json({ok:true,settings:{llm:{base_url:"",model:"",timeout_seconds:180,api_key_configured:false,api_key_source:"",environment_override:false},tencent_docs:{token_configured:false,token_source:"",environment_override:false},connections:{queryable_companies:0}}});
      if(route==="/api/agent/conversations")return json(conversation());
      if(route==="/api/resume/profile/active"){
        if(state.profile?.confirmed&&state.profile.source_resume_id&&!state.profile.profile?.source_updated_at){
          try{
            const docs=JSON.parse(localStorage.getItem("jat.resumeStudio.docs.v2")||"{}");
            const doc=(docs.items||[]).find(item=>item.id===state.profile.source_resume_id);
            if(doc?.updatedAt){state.profile.profile.source_updated_at=String(doc.updatedAt);saveState();}
          }catch(_){}
        }
        return json({ok:true,profile:state.profile});
      }
      if(route.startsWith("/api/agent/"))return json({ok:false,error:"静态演示不运行后台任务。"},404);
      return json({ok:false,error:"该接口在静态演示中不可用。"},404);
    }
    if(method!=="POST")return json({ok:false,error:"静态演示不支持此操作。"},405);
    if(route==="/api/resume/import")return json({ok:true,markdown:resumeMarkdown,source_format:"md",source_docx_base64:""});
    if(route==="/api/resume/category-advice"){
      const result={ok:true,advice:advice(String(payload.category_id||"backend"))};
      const frame=`event: complete\ndata: ${JSON.stringify(result)}\n\n`;
      return new Response(frame,{status:200,headers:{"Content-Type":"text/event-stream; charset=utf-8","Cache-Control":"no-cache"}});
    }
    if(route==="/api/resume/profile/parse"){
      const profile=profileData();
      profile.source_id=payload.source_id||"demo-resume";
      profile.source_name=payload.source_name||"演示简历";
      profile.source_updated_at=String(payload.source_updated_at||"");
      return json({ok:true,profile,_unverified_fields:[],_recovered_fields:[]});
    }
    if(route==="/api/resume/profile/confirm"){
      const docs=JSON.parse(localStorage.getItem("jat.resumeStudio.docs.v2")||"{}");
      const doc=(docs.items||[]).find(item=>item.id===payload.source_id);
      const profile={...(payload.profile||profileData()),source_id:payload.source_id||"demo-resume",source_updated_at:String(payload.profile?.source_updated_at||doc?.updatedAt||"")};
      state.profile={source_resume_id:payload.source_id||"demo-resume",confirmed:true,updated_at:new Date().toISOString(),profile};saveState();
      return json({ok:true,profile:state.profile});
    }
    if(route==="/api/resume/skills"){
      const skill={id:`static-skill-${Date.now()}`,name:String(payload.name||"演示偏好"),content:String(payload.content||"")};state.skills.push(skill);saveState();return json({ok:true,skill,skills:state.skills});
    }
    if(route==="/api/resume/skills/delete"){
      state.skills=state.skills.filter(item=>item.id!==String(payload.id||""));saveState();return json({ok:true,skills:state.skills});
    }
    if(route==="/api/agent/v2/chat")return agentStream(payload.conversation_id,payload.message);
    if(route==="/api/agent/conversations")return json({ok:true,...conversation()});
    if(route==="/api/agent/v2/approval")return json({ok:false,error:"静态演示不会执行写入操作。"},403);
    if(route==="/api/agent/v2/cancel")return json({ok:false,error:"静态演示问答已完成。"},409);
    if(route==="/api/job-catalog/favorite"){
      const keys=Array.isArray(payload.company_keys)?payload.company_keys:[payload.company_key];for(const key of keys)if(key)state.favorites[key]=Boolean(payload.favorite);saveState();return json({ok:true});
    }
    if(route==="/api/job-catalog/mark"){
      const keys=Array.isArray(payload.company_keys)?payload.company_keys:[payload.company_key];for(const key of keys)if(key)state.marks[key]=String(payload.mark||"");saveState();return json({ok:true});
    }
    if(route==="/api/job-catalog/applied"){
      const item=data.companies.find(row=>row.jobId===payload.id);if(item)state.intents[item.id]={status:"已建立跟踪意向",detail:"静态样例；不会打开官网或提交申请。"};saveState();return json({ok:true});
    }
    if(route==="/api/job-catalog/intents"){
      const item=data.companies.find(row=>row.jobId===payload.job_id);if(item)state.intents[item.id]={status:"待官网投递",detail:"静态样例；未访问招聘网站。"};saveState();return json({ok:true,intent:{intent_id:`intent-${item?.id||"demo"}`,status:"待官网投递"}});
    }
    if(route==="/api/job-catalog/intents/update"||route==="/api/job-catalog/industry-mappings")return json({ok:true});
    if(route==="/api/table/query"||route==="/api/sync"||route==="/api/job-catalog/sync")return json({ok:false,error:"静态演示不连接招聘网站或腾讯文档。"},403);
    if(route==="/api/jd/categories/regenerate")return json({ok:true,categories:categories()});
    if(route==="/api/table/delete"){
      const id=String(payload.record_uuid||payload.id||"");if(id&&!state.deleted.includes(id))state.deleted.push(id);saveState();return json(tableData());
    }
    if(route==="/api/table/company"||route==="/api/table/integrate")return json({ok:true});
    if(route==="/api/settings"||route==="/api/settings/test")return json({ok:false,error:"静态演示不保存或测试 API 密钥。"},403);
    return json({ok:false,error:"该操作在静态演示中不可用。"},403);
  }

  window.fetch = async (input, init={}) => {
    let href=typeof input==="string"?input:input?.url||String(input);
    let pathname;
    try { pathname=new URL(href,location.href).pathname; } catch (_) { return originalFetch(input,init); }
    if(pathname.startsWith("/api/"))return routeApi(pathname,init.method||input?.method||"GET",init);
    return originalFetch(input,init);
  };
  class LocalEventSource extends EventTarget {
    constructor() { super(); this.readyState=1; queueMicrotask(()=>this.dispatchEvent(new Event("open"))); }
    close() { this.readyState=2; }
  }
  LocalEventSource.CONNECTING=0;LocalEventSource.OPEN=1;LocalEventSource.CLOSED=2;
  window.EventSource=LocalEventSource;
  function prepareCapture(captureId) {
    const capture=data.captures.find(item=>item.id===captureId);
    if(!capture)return null;
    state.pendingCaptures=state.pendingCaptures.filter(item=>item.id!==capture.id);
    if(capture.kind==="new") {
      state.capturedApplications=state.capturedApplications.filter(item=>item.id!==capture.applicationId);
      delete state.appStatuses[capture.applicationId];
    } else if(capture.kind==="success") {
      state.appStatuses[capture.applicationId]=capture.beforeStatus;
    }
    saveState();
    return capture;
  }
  window.addEventListener("demo:capture",event=>{
    const capture=event.detail;
    if(!capture)return;
    if(capture.kind==="new"&&capture.newApplication) {
      state.capturedApplications=state.capturedApplications.filter(item=>item.id!==capture.applicationId);
      state.capturedApplications.push({id:capture.applicationId,companyId:capture.companyId,date:capture.newApplication.date,status:capture.newApplication.status,statusType:capture.newApplication.statusType,updated:capture.newApplication.updated,timeline:[{date:capture.newApplication.date.slice(5),title:"已投递",detail:"完成虚构招聘页面中的样例申请。"},{date:capture.newApplication.updated.slice(5),title:"捕获并保存",detail:"从模拟招聘网站捕获状态并新增工作台记录。"}]});
    } else if(capture.kind==="success") {
      state.appStatuses[capture.applicationId]=capture.afterStatus;
    } else if(capture.kind==="review") {
      state.pendingCaptures=state.pendingCaptures.filter(item=>item.id!==capture.id);
      state.pendingCaptures.push({id:capture.id,companyId:capture.companyId,applicationId:capture.applicationId,status:capture.pageStatus,role:capture.pageRole,date:capture.date});
    }
    state.replayed=state.replayed||{};state.replayed[capture.id]=true;saveState();
  });
  window.StaticDemo={prepareCapture,getConfirmedResumeProfile(){return state.profile?.confirmed===true?state.profile.profile:null;},reset(){try{localStorage.removeItem(storageKey);localStorage.removeItem("jat.static-dashboard-demo.v2");localStorage.removeItem("jat.static-dashboard-demo.v1");localStorage.removeItem("jat.resumeStudio.docs.v2");localStorage.removeItem("jat.resumeStudio.docs.v1");}catch(_){}location.reload();},resumeMarkdown};
})();
