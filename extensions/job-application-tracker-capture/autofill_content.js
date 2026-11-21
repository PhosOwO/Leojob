(() => {
  const scannerInstanceKey = "__jatAutofillInstalled_0_1_28";
  if (globalThis[scannerInstanceKey]) return;
  let lastFocusedControl = null;
  const jatFilledControls = new WeakSet();
  const jatUserInteractedControls = new WeakSet();
  const FILLABLE_TARGET_SELECTOR = 'input:not([type="radio"]):not([type="checkbox"]):not([type="file"]), textarea, select, [contenteditable="true"], [role="textbox"], [role="combobox"], [role="listbox"]';
  let moduleHeadingCache = null;
  let moduleHeadingDescendants = new WeakMap();
  let navigationHeadingCache = new WeakMap();
  let navigationListCache = new WeakMap();
  let headingTextCache = new WeakMap();
  let descendantControlCountCache = new WeakMap();

  function resetModuleHeadingCache() {
    moduleHeadingCache = null;
    moduleHeadingDescendants = new WeakMap();
    navigationHeadingCache = new WeakMap();
    navigationListCache = new WeakMap();
    headingTextCache = new WeakMap();
    descendantControlCountCache = new WeakMap();
  }

  function cachedHeadingText(node) {
    if (!node) return "";
    let text = headingTextCache.get(node);
    if (text === undefined) {
      text = textWithoutControls(node).replace(/\s+/g, " ").trim();
      headingTextCache.set(node, text);
    }
    return text;
  }

  function rememberFocusedControl(event) {
    const path = event.composedPath?.() || [event.target];
    const target = path.find(node => node instanceof Element && node.matches?.(FILLABLE_TARGET_SELECTOR));
    if (target && !target.disabled && target.getAttribute("aria-disabled") !== "true") {
      lastFocusedControl = target;
      if (event.isTrusted && (event.type === "pointerdown" || event.type === "keydown")) jatUserInteractedControls.add(target);
      chrome.runtime.sendMessage({ type: "jatManualTargetFocused" }).catch(() => {});
    }
  }

  document.addEventListener("focusin", rememberFocusedControl, true);
  document.addEventListener("pointerdown", rememberFocusedControl, true);
  document.addEventListener("keydown", rememberFocusedControl, true);
  document.addEventListener("input", clearProfileFillMarker, true);
  document.addEventListener("change", clearProfileFillMarker, true);

  function clearProfileFillMarker(event) {
    const element = event.target;
    if (!event.isTrusted || !(element instanceof Element) || element.getAttribute("data-jat-filled-from-profile") !== "true") return;
    jatFilledControls.delete(element);
    element.removeAttribute("data-jat-filled-from-profile");
  }

  const fields = [
    { keys: ["姓名拼音", "拼音姓名", "pinyin name"], value: p => p.basic?.pinyin_name || p.application_extra?.pinyin_name },
    { keys: ["曾用名", "曾用姓名"], value: p => p.basic?.former_name || p.application_extra?.former_name },
    { keys: ["first name", "given name"], value: p => p.basic?.first_name || p.basic?.given_name || p.application_extra?.first_name },
    { keys: ["last name", "family name", "surname"], value: p => p.basic?.last_name || p.basic?.family_name || p.application_extra?.last_name },
    { keys: ["name", "姓名", "称呼"], value: p => p.basic?.name },
    { keys: ["email", "邮箱", "电子邮件"], value: p => p.basic?.email },
    { keys: ["紧急联系人姓名"], value: p => p.basic?.emergency_name || p.application_extra?.emergency_name },
    { keys: ["紧急联系人关系"], value: p => p.basic?.emergency_relation || p.application_extra?.emergency_relation },
    { keys: ["紧急联系人电话", "紧急联系人手机"], value: p => p.basic?.emergency_phone || p.application_extra?.emergency_phone },
    { keys: ["phone", "手机号码", "手机", "联系电话", "电话"], value: p => p.basic?.phone || p.application_extra?.phone },
    { keys: ["出生年月", "出生日期", "生日"], value: p => p.basic?.birth_date || p.application_extra?.birth_date },
    { keys: ["性别"], value: p => p.basic?.gender || p.application_extra?.gender },
    { keys: ["民族"], value: p => p.basic?.ethnicity || p.application_extra?.ethnicity },
    { keys: ["政治面貌"], value: p => p.basic?.political_status || p.application_extra?.political_status },
    { keys: ["婚姻状况"], value: p => p.basic?.marital_status || p.application_extra?.marital_status },
    { keys: ["证件类型"], value: p => p.basic?.id_type || p.application_extra?.id_type },
    { keys: ["证件号码", "身份证号"], value: p => p.basic?.id_number || p.application_extra?.id_number },
    { keys: ["年龄"], value: p => p.basic?.age || p.application_extra?.age },
    { keys: ["身高"], value: p => p.basic?.height_cm || p.application_extra?.height_cm },
    { keys: ["体重"], value: p => p.basic?.weight_kg || p.application_extra?.weight_kg },
    { keys: ["健康状况"], value: p => p.basic?.health_status || p.application_extra?.health_status },
    { keys: ["重大疾病史", "疾病史"], value: p => p.basic?.major_illness_history || p.application_extra?.major_illness_history },
    { keys: ["籍贯（省）", "籍贯省"], value: p => p.basic?.native_province || p.application_extra?.native_province },
    { keys: ["籍贯（市）", "籍贯市"], value: p => p.basic?.native_city || p.application_extra?.native_city },
    { keys: ["籍贯（区县）", "籍贯区县", "籍贯县"], value: p => p.application_extra?.native_county },
    { keys: ["户口所在地（省）", "户籍省"], value: p => p.application_extra?.registered_province },
    { keys: ["户口所在地（市）", "户籍市"], value: p => p.application_extra?.registered_city },
    { keys: ["户口所在地（区县）", "户籍区县"], value: p => p.application_extra?.registered_county },
    { keys: ["户口性质"], value: p => p.application_extra?.hukou_type },
    { keys: ["高考生源地（省）", "生源地省"], value: p => p.application_extra?.exam_province },
    { keys: ["高考生源地（市）", "生源地市"], value: p => p.application_extra?.exam_city },
    { keys: ["家庭住址", "家庭地址"], value: p => p.application_extra?.family_address },
    { keys: ["现居住地", "目前住址"], value: p => p.application_extra?.current_address },
    { keys: ["目前所在城市", "当前所在城市", "所在城市", "所在地", "现居城市", "当前所在地"], value: p => p.basic?.city, sections: ["basic"] },
    { keys: ["最高学历"], value: p => p.application_extra?.highest_education || highestEducationRow(p)?.education_level, sections: ["basic"] },
    { keys: ["最高学位"], value: p => p.application_extra?.highest_degree || highestEducationRow(p)?.degree, sections: ["basic"] },
    { keys: ["最高学历毕业院校", "最高学历院校", "最高学历学校"], value: p => p.application_extra?.highest_school || highestEducationRow(p)?.school, sections: ["basic"] },
    { keys: ["最高学历所学专业", "最高学历专业"], value: p => p.application_extra?.highest_major || highestEducationRow(p)?.major, sections: ["basic"] },
    { keys: ["学习形式"], value: p => p.application_extra?.study_form },
    { keys: ["毕业时间"], value: p => p.application_extra?.graduation_month },
    { keys: ["专业排名"], value: p => p.application_extra?.major_rank },
    { keys: ["学生干部"], value: p => p.application_extra?.student_leader },
    { keys: ["双学位"], value: p => p.application_extra?.double_degree },
    { keys: ["专升本"], value: p => p.application_extra?.transfer_student },
    { keys: ["高中毕业学校", "高中学校"], value: p => p.application_extra?.high_school },
    { keys: ["外语语种", "外语"], value: p => p.application_extra?.foreign_language },
    { keys: ["外语等级", "英语等级"], value: p => p.application_extra?.language_level },
    { keys: ["外语成绩", "语言成绩"], value: p => p.application_extra?.language_score },
    { keys: ["计算机水平"], value: p => p.application_extra?.computer_level },
    { keys: ["技能特长"], value: p => p.basic?.special_skills || p.application_extra?.special_skills },
    { keys: ["期待工作地点", "期望工作地点", "期望城市", "意向工作地点"], value: p => p.job_intent?.preferred_location || p.application_extra?.preferred_location, sections: ["job_intent"] },
    { keys: ["可到岗时间", "到岗时间"], value: p => p.application_extra?.available_date },
    { keys: ["服从调剂"], value: p => p.application_extra?.relocation },
    { keys: ["专项招聘类别"], value: p => p.application_extra?.special_recruitment },
    { keys: ["奖励荣誉", "所获荣誉"], value: p => p.application_extra?.honors },
    { keys: ["目标职位", "应聘职位", "期望职位"], value: p => p.job_intent?.target_role || p.basic?.target_role, sections: ["job_intent"] },
    { keys: ["最近公司"], value: p => p.experience?.[0]?.company || p.application_extra?.recent_company, sections: ["basic"] },
    { keys: ["项目名称"], value: p => p.projects?.[0]?.name },
    { keys: ["项目描述"], value: p => p.projects?.[0]?.summary },
    { keys: ["职责"], value: p => p.projects?.[0]?.role, sections: ["projects"] },
    { keys: ["本人职责", "项目中职责"], value: p => p.projects?.[0]?.responsibility, sections: ["projects"] },
    { keys: ["技能", "专业技能"], value: p => (p.skills || []).map(x => x.text).filter(Boolean).join("、") },
    { keys: ["预计入职时间", "到岗时间"], value: p => p.job_intent?.expected_start_date || p.application_extra?.available_date },
    { keys: ["期望薪资", "期望月薪"], value: p => p.job_intent?.expected_salary || p.application_extra?.expected_salary },
    { keys: ["工作经验", "工作年限"], value: p => p.job_intent?.work_years || p.application_extra?.work_years },
    { keys: ["学院", "院系"], value: p => p.application_extra?.education_college, sections: ["education"] },
    { keys: ["专业课程"], value: p => p.education?.[0]?.courses || p.application_extra?.education_courses },
    { keys: ["研究方向"], value: p => p.education?.[0]?.research_direction || p.application_extra?.research_direction },
    { keys: ["毕业论文"], value: p => p.education?.[0]?.thesis || p.application_extra?.thesis },
    { keys: ["GPA", "成绩"], value: p => p.education?.[0]?.gpa || p.application_extra?.gpa },
    { keys: ["专业排名"], value: p => p.education?.[0]?.major_rank || p.application_extra?.major_rank },
    { keys: ["导师"], value: p => p.education?.[0]?.advisor || p.application_extra?.advisor },
    { keys: ["工资", "薪资"], value: p => p.experience?.[0]?.salary || p.application_extra?.work_salary },
    { keys: ["工作职责", "工作成果", "工作内容", "工作描述", "职责描述", "工作业绩"], value: p => p.experience?.[0]?.achievements || p.experience?.[0]?.summary || p.application_extra?.work_achievements },
    { keys: ["项目成果"], value: p => p.projects?.[0]?.outcomes || p.application_extra?.project_outcomes },
    { keys: ["本人职责"], value: p => p.projects?.[0]?.responsibility || p.application_extra?.project_responsibility },
    { keys: ["获奖时间"], value: p => p.awards?.[0]?.date || p.application_extra?.award_date },
    { keys: ["奖励名称", "奖项名称"], value: p => p.awards?.[0]?.name || p.application_extra?.award_name },
    { keys: ["奖励等级"], value: p => p.awards?.[0]?.level || p.application_extra?.award_level },
    { keys: ["外语语种"], value: p => p.language_skills?.[0]?.language || p.application_extra?.foreign_language, sections: ["language_skills"] },
    { keys: ["语言类型"], value: p => p.language_skills?.[0]?.language || p.application_extra?.foreign_language, sections: ["language_skills"] },
    { keys: ["掌握程度"], value: p => p.language_skills?.[0]?.proficiency || p.language_skills?.[0]?.level, sections: ["language_skills"] },
    { keys: ["听说", "听说能力"], value: p => p.language_skills?.[0]?.listening_speaking, sections: ["language_skills"] },
    { keys: ["读写", "读写能力"], value: p => p.language_skills?.[0]?.reading_writing, sections: ["language_skills"] },
    { keys: ["证书名称"], value: p => safeCertificateName(p.certificates?.[0]?.name) || safeCertificateName(p.application_extra?.certificate_name) },
    { keys: ["论文名称"], value: p => p.publications?.[0]?.title || p.application_extra?.publication_title },
    { keys: ["刊物名称"], value: p => p.publications?.[0]?.journal || p.application_extra?.journal },
    { keys: ["专利名称"], value: p => p.patents?.[0]?.name || p.application_extra?.patent_name },
    { keys: ["专利编号"], value: p => p.patents?.[0]?.number || p.application_extra?.patent_number },
    { keys: ["自我描述", "自我评价", "简介"], value: p => p.self_evaluation || p.application_extra?.self_evaluation },
    { keys: ["兴趣爱好"], value: p => p.hobbies || p.application_extra?.hobbies },
    { keys: ["作品链接"], value: p => p.portfolio?.[0]?.link || p.application_extra?.portfolio_link },
    { keys: ["竞赛名称"], value: p => p.competitions?.[0]?.name || p.application_extra?.competition_name },
  ];

  function labelFor(element) {
    const root = element.getRootNode();
    const labelledBy = (element.getAttribute("aria-labelledby") || "").split(/\s+/).filter(Boolean)
      .map(id => root.getElementById?.(id) || root.querySelector?.(`#${CSS.escape(id)}`))
      .map(node => textWithoutControls(node));
    const associatedLabel = element.id ? root.querySelector?.(`label[for="${CSS.escape(element.id)}"]`) : null;
    const parentLabel = element.closest("label");
    const group = element.closest("fieldset, [role=group], [role=radiogroup]");
    const legend = group?.querySelector("legend");
    const container = element.closest("[data-field]") || element.closest(".form-item")
      || element.closest('[class*="form-group"]') || element.closest('[class*="field"]') || element.parentElement;
    const controls = container ? [...container.querySelectorAll("input,textarea,select,[role=combobox],[role=textbox]")] : [];
    const nearbyLabel = container && controls.length <= 8 ? [...container.querySelectorAll('label, [class*="label" i], [class*="title" i]')]
      .filter(node => node !== element && !node.contains(element)
        && (node.compareDocumentPosition(element) & Node.DOCUMENT_POSITION_FOLLOWING)
        && !controls.some(control => control !== element
          && (node.compareDocumentPosition(control) & Node.DOCUMENT_POSITION_FOLLOWING)
          && (control.compareDocumentPosition(element) & Node.DOCUMENT_POSITION_FOLLOWING)))
      .sort((left, right) => left.compareDocumentPosition(right) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1)
      .pop() : null;
    const candidates = [
      ...(element.labels ? [...element.labels].map(node => textWithoutControls(node)) : []),
      associatedLabel ? textWithoutControls(associatedLabel) : "",
      parentLabel ? textWithoutControls(parentLabel) : "",
      ...labelledBy, element.getAttribute("aria-label"),
      legend ? textWithoutControls(legend) : "",
      element.previousElementSibling ? textWithoutControls(element.previousElementSibling) : "",
      nearbyLabel ? textWithoutControls(nearbyLabel) : "",
      element.getAttribute("title"), element.getAttribute("name"), element.getAttribute("autocomplete")
      , element.getAttribute("placeholder")
    ];
    const controlValues = [...new Set(currentValue(element).split(/\s+/).filter(value => value.length > 1))]
      .sort((left, right) => right.length - left.length);
    const cleaned = [...new Set(candidates.map(text => {
      let label = String(text || "").replace(/\s+/g, " ").trim();
      for (const value of controlValues) label = label.split(value).join(" ");
      return label.replace(/\s+/g, " ").trim();
    }).filter(text => text && !/^(?:nope|new[-_]password)$/i.test(text)))];
    return cleaned[0]?.toLocaleLowerCase() || "";
  }

  function textWithoutControls(node) {
    if (!node) return "";
    const clone = node.cloneNode(true);
    clone.querySelectorAll?.('input, textarea, select, button, [contenteditable="true"], [role="textbox"], [role="combobox"]')
      .forEach(control => control.remove());
    return String(clone.innerText || clone.textContent || "").trim();
  }

  function isExactModuleHeading(text) {
    const normalized = globalThis.JATProfileTaxonomy?.normalize(text);
    return Boolean(normalized && Object.values(globalThis.JATProfileTaxonomy?.moduleAliases || {})
      .some(aliases => aliases.some(alias => globalThis.JATProfileTaxonomy?.normalize(alias) === normalized)));
  }

  function sectionContextFor(element) {
    const fieldLabel = labelFor(element);
    const controlValues = [...new Set(currentValue(element).split(/\s+/).filter(value => value.length > 1))]
      .sort((left, right) => right.length - left.length);
    const cleanHeadingText = value => {
      let text = String(value || "").replace(/\s+/g, " ").trim();
      for (const value of controlValues) text = text.split(value).join(" ");
      return text.replace(/\s+/g, " ").trim();
    };
    const headingText = node => cleanHeadingText(textWithoutControls(node));
    const knownFieldAliases = Object.values(globalThis.JATProfileTaxonomy?.fieldAliases || {}).flat();
    const isFieldLabel = text => text.toLocaleLowerCase() === fieldLabel
      || globalThis.JATProfileTaxonomy?.fieldAliasMatches(text, [fieldLabel, ...knownFieldAliases]);
    const selectors = 'h1, h2, h3, h4, h5, h6, legend, [role="heading"], [class*="section-title" i], [class*="sectionTitle"], [class*="block-title" i], [class*="blockTitle"], [class*="form-title" i], [class*="formTitle"], span, p, div';
    const resolveHeading = text => {
      if (!text || text.length > 100 || (isFieldLabel(text) && !isExactModuleHeading(text))) return null;
      const resolution = globalThis.JATProfileTaxonomy?.resolveModule(text);
      return ["high", "fuzzy"].includes(resolution?.confidence)
        ? { text: text.slice(0, 100), module: resolution.module, score: resolution.score || 0 }
        : null;
    };
    let branch = element;
    let container = element.parentElement;
    while (container && container !== document.body) {
      const localStrong = [...container.querySelectorAll("strong")]
        .filter(node => node !== element && !node.contains(element)
          && (node.compareDocumentPosition(element) & Node.DOCUMENT_POSITION_FOLLOWING)
          && !node.querySelector("input,textarea,select,button"))
        .sort((left, right) => left.compareDocumentPosition(right) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1)
        .pop();
      const localStrongMatch = resolveHeading(headingText(localStrong || document.createElement("span")));
      if (localStrongMatch) return { section: localStrongMatch.text, ambiguous: false };
      const semanticHeading = container.matches?.("fieldset")
        ? headingText(container.querySelector("legend")) : "";
      const semanticLabel = cleanHeadingText(container.getAttribute?.("aria-label"));
      const semanticMatch = resolveHeading(semanticHeading) || resolveHeading(semanticLabel);
      if (semanticMatch) return { section: semanticMatch.text, ambiguous: false };

      // Only consider headings before the branch containing this control.
      // Searching every descendant at each ancestor also sees titles from
      // neighboring sections that happen to share a layout wrapper.
      for (let sibling = branch.previousElementSibling; sibling; sibling = sibling.previousElementSibling) {
        const headingNodes = moduleHeadingNodes(sibling).filter(node => node.matches?.(selectors));
        const matches = headingNodes.map(node => resolveHeading(headingText(node))).filter(Boolean);
        if (!matches.length) continue;
        const modules = new Set(matches.map(match => match.module));
        if (modules.size > 1) return { section: "", ambiguous: true };
        matches.sort((left, right) => right.score - left.score);
        return { section: matches[0].text, ambiguous: false };
      }
      branch = container;
      container = container.parentElement;
    }
    return { section: "", ambiguous: false };
  }

  function sectionFor(element) {
    return sectionContextFor(element).section;
  }

  const synonyms = globalThis.JATProfileTaxonomy?.fieldAliases || {};
  const repeatableFieldAliases = {
    awards: { name: ["奖励名称", "奖项名称"], level: ["奖励等级"], date: ["获奖时间"], description: ["获奖描述"] },
    language_skills: { language: ["外语语种", "语言类型"], certificate: ["语言证书"], level: ["语言等级"],
      proficiency: ["掌握程度"], listening_speaking: ["听说能力"], reading_writing: ["读写能力"] },
    projects: { name: ["项目名称"], responsibility: ["项目职责"] },
    internships: { achievements: ["实习内容", "工作职责", "职责", "工作内容"] },
    computer_skills: { skill_type: ["计算机技能类型"], details: ["技能内容"], proficiency: ["熟练程度"] },
    certificates: { name: ["证书名称", "资格证书"], date: ["获得时间"], number: ["证书编号"], description: ["证书说明"] },
    family_members: { name: ["家庭成员姓名"], relation: ["与本人关系"], birth_date: ["家庭成员出生日期"], phone: ["家庭成员电话"] },
    publications: { title: ["论文名称", "发表论文"], journal: ["刊物名称"], date: ["发表时间"] },
    patents: { name: ["专利名称"], number: ["专利编号"], date: ["申请时间"] },
    portfolio: { name: ["作品名称"], link: ["作品链接"], description: ["作品描述"] },
    competitions: { name: ["竞赛名称", "比赛名称"], time: ["竞赛时间"], details: ["竞赛内容"] },
    skills: { text: ["技能名称", "专业技能"], category: ["技能类别"] }
  };

  const MODULE_LABELS = {
    basic: "基础信息", job_intent: "求职意向", education: "教育经历", experience: "工作经历",
    internships: "实习经历", campus_experience: "在校经历", projects: "项目经验", language_skills: "语言能力", awards: "获奖经历",
    computer_skills: "计算机技能", certificates: "证书信息", family_members: "家庭成员", publications: "论文发表",
    patents: "专利信息", portfolio: "作品集", competitions: "竞赛经历", skills: "专业技能",
    self_evaluation: "自我描述", application_extra: "补充资料"
  };
  const REPEATABLE_PROFILE_MODULES = ["education", "experience", "internships", "campus_experience", "projects",
    "language_skills", "awards", "computer_skills", "certificates", "family_members", "publications", "patents",
    "portfolio", "competitions", "skills"];
  const FIELD_MEANINGS = {
    name: "候选人本人的姓名", pinyin_name: "候选人姓名的拼音", former_name: "候选人的曾用名",
    first_name: "候选人的名", given_name: "候选人的名", last_name: "候选人的姓", family_name: "候选人的姓",
    email: "候选人本人的电子邮箱", phone: "候选人本人的联系电话",
    gender: "候选人的性别", birth_date: "候选人的出生日期", id_type: "候选人证件的类型", id_number: "候选人证件号码",
    city: "候选人目前居住或所在城市", preferred_location: "候选人期望工作的城市或地点", work_years: "候选人的累计工作年限",
    expected_salary: "候选人期望的薪资", expected_start_date: "候选人预计可入职时间", salary: "该段工作经历中的薪资",
    school: "该段教育经历就读的学校", college: "该段教育经历所属学院或院系", major: "该段教育经历的专业",
    degree: "该段教育经历取得的学位", education_level: "该段教育经历的学历层次",
    start_date: "该段记录的开始日期", end_date: "该段记录的结束日期", time_range: "该段记录的完整起止时间",
    company: "该段工作或实习经历所在的公司或雇主", role: "该段工作、实习或项目记录中的职位或承担角色",
    summary: "该段工作、实习或项目记录的职责内容或描述", achievements: "该段工作经历取得的成果",
    responsibility: "该项目经历中本人承担的具体职责", bullets: "该项目经历中本人完成的具体工作要点",
    outcomes: "该项目经历取得的结果或成果",
    name_project: "项目名称", language: "掌握的语言种类", proficiency: "语言掌握程度", level: "语言或证书等级",
    listening_speaking: "语言听力和口语能力", reading_writing: "语言阅读和书写能力",
    self_evaluation: "候选人对自己的个人评价或简介", date: "该条获奖经历的获奖时间",
    award_name: "获奖经历中的奖项名称", school_name: "教育经历中的学校名称", text: "技能或专业技能内容",
    certificate: "语言能力或技能对应的证书名称", score: "语言考试或证书分数", description: "该条资料的描述内容",
    foreign_language: "候选人掌握的外语语种", language_level: "外语或英语等级", language_score: "外语考试成绩",
    award_date: "获奖经历中的获奖时间", graduation_month: "该段教育经历的毕业时间",
    age: "候选人的年龄", website: "候选人的个人主页或作品网址", id_number: "候选人的证件号码",
    height_cm: "候选人的身高", weight_kg: "候选人的体重", ethnicity: "候选人的民族",
    political_status: "候选人的政治面貌", marital_status: "候选人的婚姻状况", health_status: "候选人的健康状况",
    major_illness_history: "候选人的重大疾病史", special_skills: "候选人的技能特长",
    native_place: "候选人的籍贯", native_province: "候选人籍贯所在省份", native_city: "候选人籍贯所在城市",
    native_county: "候选人籍贯所在区县", hukou: "候选人的户籍信息", hukou_type: "候选人的户口性质",
    registered_province: "候选人户口所在省份", registered_city: "候选人户口所在城市", registered_county: "候选人户口所在区县",
    source_place: "候选人的生源地", exam_province: "候选人的高考生源省份", exam_city: "候选人的高考生源城市",
    family_address: "候选人的家庭住址", current_address: "候选人的现居住地址", mailing_address: "候选人的通信地址",
    emergency_name: "候选人紧急联系人的姓名", emergency_relation: "候选人与紧急联系人的关系", emergency_phone: "紧急联系人的电话",
    target_role: "候选人期望或应聘的职位", employment_type: "候选人期望的工作类型", current_salary: "候选人当前薪资",
    relocation: "候选人是否接受工作地点调剂", special_category: "候选人的专项招聘类别",
    department: "该段工作经历所属部门", location: "该段工作或项目所在地点", referee_name: "该段工作经历的证明人姓名",
    referee_role: "该段工作经历证明人的职位", referee_contact: "该段工作经历证明人的联系方式",
    leaving_reason: "该段工作经历的离职原因", subordinate_count: "该段工作经历管理的下属人数",
    experience_type: "该段在校经历的类型", skill_type: "该条计算机技能的类型", details: "该条计算机技能的具体内容",
    number: "该证书、专利或奖项的编号", relation: "该家庭成员与候选人的关系", political_status: "该家庭成员的政治面貌",
    journal: "该论文发表的刊物名称", author_role: "候选人在该论文中的作者身份", impact_factor: "该论文刊物的影响因子",
    type: "该专利的类型", outcome: "该专利或项目取得的成果", link: "该记录对应的网页链接",
    time: "该竞赛的参与时间", category: "该技能所属类别", hobbies: "候选人的兴趣爱好",
    native_place: "候选人的籍贯", registered_province: "候选人户口所在省份", registered_city: "候选人户口所在城市",
    advisor: "该段教育经历的导师姓名", courses: "该段教育经历修读的专业课程", gpa: "该段教育经历的 GPA 或平均成绩",
    links: "该项目经历关联的链接列表", major_rank: "该段教育经历的专业排名", minor: "该段教育经历的辅修或双学位专业",
    overseas: "该段教育经历是否为海外经历", recent_company: "候选人最近任职的公司",
    research_direction: "该段教育经历的研究方向", study_form: "该段教育经历的学习形式",
    thesis: "该段教育经历的毕业论文题目或内容", title: "该条经历、职位或论文的名称",
    work_type: "该段工作经历的用工或工作类型"
  };

  function moduleFromLabel(label) {
    return globalThis.JATProfileTaxonomy?.resolveModule(label).module || "other";
  }

  function moduleForCandidate(item, section = sectionFor(item.element)) {
    const sectionModule = moduleFromLabel(section);
    if (sectionModule !== "other") return sectionModule;
    return globalThis.JATProfileTaxonomy?.resolveFieldModule(item.label).module || "other";
  }

  function normalizeFieldLabel(value) {
    return globalThis.JATProfileTaxonomy?.normalize(value) || String(value || "").toLocaleLowerCase();
  }

  function queryOpenShadowRoots(root, selector) {
    const matches = [];
    const visited = new Set();
    const visit = scope => {
      if (!scope?.querySelectorAll || visited.has(scope)) return;
      visited.add(scope);
      matches.push(...scope.querySelectorAll(selector));
      for (const element of scope.querySelectorAll("*")) if (element.shadowRoot) visit(element.shadowRoot);
    };
    visit(root);
    return [...new Set(matches)];
  }

  function moduleHeadingNodes(root = document) {
    if (!moduleHeadingCache) {
      const semantic = 'h1,h2,h3,h4,h5,h6,legend,[role="heading"],[class*="section-title" i],[class*="sectionTitle"],[class*="block-title" i],[class*="blockTitle"],[class*="form-title" i],[class*="formTitle"]';
      const aliases = Object.values(globalThis.JATProfileTaxonomy?.fieldAliases || {}).flat();
      const candidates = queryOpenShadowRoots(document, `${semantic},span,p,div`);
      moduleHeadingCache = candidates.filter(node => {
        if (isNavigationModuleHeading(node)) return false;
        if (!node.matches(semantic)) {
          if (node.querySelector("input,textarea,select,button,[contenteditable=true]") || node.childElementCount > 1) return false;
          const text = cachedHeadingText(node);
          if (!text || text.length > 40 || (globalThis.JATProfileTaxonomy?.fieldAliasMatches(text, aliases) && !isExactModuleHeading(text))) return false;
          if (!["high", "fuzzy"].includes(globalThis.JATProfileTaxonomy?.resolveModule(text)?.confidence)) return false;
        }
      let ancestor = node.parentElement;
        while (ancestor && ancestor !== document.body) {
          if (hasFormControls(ancestor)) return true;
          ancestor = ancestor.parentElement;
        }
        return false;
      });
      for (const heading of moduleHeadingCache) {
        let ancestor = heading;
        while (ancestor && ancestor !== document) {
          const descendants = moduleHeadingDescendants.get(ancestor) || [];
          descendants.push(heading);
          moduleHeadingDescendants.set(ancestor, descendants);
          ancestor = ancestor.parentElement;
        }
      }
    }
    return root === document ? moduleHeadingCache : moduleHeadingDescendants.get(root) || [];
  }

  function hasFormControls(node) {
    let count = descendantControlCountCache.get(node);
    if (count === undefined) {
      count = node.querySelectorAll("input,textarea,select").length;
      descendantControlCountCache.set(node, count);
    }
    return count > 0;
  }

  function isNavigationModuleHeading(node) {
    const cached = navigationHeadingCache.get(node);
    if (cached !== undefined) return cached;
    let result = false;
    if (node.closest("nav,header,aside,[role=navigation],[role=tablist],[role=tree],a,button,[role=button],[role=tab],[aria-current],[aria-selected]")) return true;
    const listItem = node.closest("li");
    const list = listItem?.parentElement;
    if (list && ["UL", "OL"].includes(list.tagName) && listItem.parentElement === list) {
      let modules = navigationListCache.get(list);
      if (!modules) {
        modules = [...list.children].filter(item => item.tagName === "LI").map(item => {
          const text = cachedHeadingText(item);
          const resolution = globalThis.JATProfileTaxonomy?.resolveModule(text);
          return text.length <= 60 && ["high", "fuzzy"].includes(resolution?.confidence) ? resolution.module : "";
        }).filter(Boolean);
        navigationListCache.set(list, modules);
      }
      const currentText = cachedHeadingText(listItem);
      const currentModule = globalThis.JATProfileTaxonomy?.resolveModule(currentText)?.module;
      if (new Set(modules).size >= 2 && modules.includes(currentModule)) result = true;
    }
    if (result) { navigationHeadingCache.set(node, true); return true; }
    const moduleAliases = Object.values(globalThis.JATProfileTaxonomy?.moduleAliases || {}).flat();
    let ancestor = node.parentElement;
    while (ancestor && ancestor !== document.body) {
      // A shared form ancestor can contain many module headings and action
      // buttons. Stop before treating its contents as a navigation menu.
      if (ancestor.querySelector("input,textarea,select")) break;
      const controls = ancestor.querySelectorAll('a,button,[role=button],[role=tab],[aria-current],[aria-selected],[onclick]');
      if (controls.length >= 2) {
        const moduleLabels = [...ancestor.querySelectorAll("span,p,div")].filter(candidate => {
          if (candidate.childElementCount > 1 || candidate.querySelector("input,textarea,select,button")) return false;
          const text = cachedHeadingText(candidate);
          return text.length <= 40 && globalThis.JATProfileTaxonomy?.fieldAliasMatches(text, moduleAliases);
        });
        if (moduleLabels.length >= 2) { result = true; break; }
      }
      ancestor = ancestor.parentElement;
    }
    navigationHeadingCache.set(node, result);
    return result;
  }

  function highestEducationRow(profile) {
    const rows = Array.isArray(profile?.education) ? profile.education : [];
    const rank = value => {
      const text = String(value || "").toLowerCase();
      if (/博士|ph\.?d/.test(text)) return 6;
      if (/硕士|研究生|master/.test(text)) return 5;
      if (/本科|学士|bachelor/.test(text)) return 4;
      if (/大专|专科|associate/.test(text)) return 3;
      if (/高中|中专|职高/.test(text)) return 2;
      if (/初中/.test(text)) return 1;
      return 0;
    };
    return rows.reduce((best, row) => rank(row?.education_level || row?.degree) > rank(best?.education_level || best?.degree) ? row : best, null);
  }

  function safeCertificateName(value) {
    const text = String(value || "").trim();
    return text.length <= 100 && !/[\r\n#•]|(?:熟悉|具备|参与建设|开发经验)/.test(text) ? text : "";
  }

  function experienceRows(profile, module) {
    const rows = Array.isArray(profile[module]) ? profile[module] : [];
    return REPEATABLE_PROFILE_MODULES.includes(module) ? rows : [];
  }

  function addRecordButton(section, module) {
    const words = module === "internships" ? /添加.*(实习|经历)|新增.*(实习|经历)|添加一条|新增一条/i
      : module === "campus_experience" ? /添加.*(在校|经历)|新增.*(在校|经历)|添加一条|新增一条/i
        : module === "experience" ? /添加.*(工作|经历)|新增.*(工作|经历)|添加一条|新增一条/i
        : module === "projects" ? /添加.*(项目|经历)|新增.*(项目|经历)|添加一条|新增一条/i
          : /添加.*(教育|经历)|新增.*(教育|经历)|添加一条|新增一条/i;
    const buttons = [...section.querySelectorAll("button,[role=button]")].filter(button => {
      if (!isVisibleField(button)) return false;
      const name = String(button.getAttribute("aria-label") || button.innerText || button.textContent || "")
        .replace(/[+＋]/g, " ").replace(/\s+/g, " ").trim();
      const genericAdd = /^(?:添加|新增)(?:\s*(?:一条|记录|经历|教育经历|工作经历|实习经历|项目经历))?$/.test(name);
      return genericAdd || words.test(name);
    });
    return buttons.length === 1 ? buttons[0] : null;
  }

  function isSemanticRecordCard(node) {
    if (node.matches?.("[data-record]")) return true;
    const known = /^(?:record|record[-_](?:item|card|row)|experience[-_](?:item|card)|education[-_](?:item|card))$/i;
    return String(node.className || "").split(/\s+/).some(token => known.test(token));
  }

  function recordBlocks(root) {
    const descendantControlCounts = new WeakMap();
    for (const control of root.querySelectorAll("input,textarea,select")) {
      let ancestor = control.parentElement;
      while (ancestor) {
        descendantControlCounts.set(ancestor, (descendantControlCounts.get(ancestor) || 0) + 1);
        if (ancestor === root) break;
        ancestor = ancestor.parentElement;
      }
    }
    const controlCount = node => descendantControlCounts.get(node) || 0;
    const indexed = [...root.querySelectorAll("[data-record-index], [data-row-index]")]
      .filter(node => controlCount(node) > 0);
    if (indexed.length) return indexed;
    const semanticCards = [...root.querySelectorAll("[data-record], [class]")].filter(isSemanticRecordCard)
      .filter(node => controlCount(node) > 0);
    const genericGroups = new Map();
    for (const node of root.querySelectorAll("*")) {
      const count = controlCount(node);
      if (count < 3 || !node.parentElement) continue;
      const signature = `${node.tagName}|${String(node.className || "").trim()}`;
      const key = node.parentElement;
      const group = genericGroups.get(key) || new Map();
      const rows = group.get(signature) || [];
      rows.push(node);
      group.set(signature, rows);
      genericGroups.set(key, group);
    }
    const inferredGroups = [...genericGroups.values()].flatMap(group => [...group.values()]
      .filter(nodes => nodes.length > 1 && nodes.every(node => controlCount(node) >= 3)));
    const inferred = inferredGroups.sort((left, right) =>
      Math.min(...right.map(controlCount)) - Math.min(...left.map(controlCount)));
    const candidates = semanticCards.length ? semanticCards
      : [...root.querySelectorAll("fieldset")].filter(node => node.querySelectorAll("input,textarea,select").length > 0);
    if (!candidates.length && inferred?.length) return inferred[0];
    const leaves = candidates.filter(node => !candidates.some(other => other !== node && node.contains(other)));
    return leaves.length ? leaves : [root];
  }

  function recordGrowthSnapshot(root) {
    return {
      blocks: recordBlocks(root),
      controls: [...root.querySelectorAll("input,textarea,select")].filter(isVisibleField).length
    };
  }

  function waitForRecordGrowth(root, previous, expectedCount, timeoutMs = 5000) {
    return new Promise(resolve => {
      let finished = false;
      let scheduled = false;
      let scheduleTimer;
      let stableTimer;
      let lastControlCount = previous.controls;
      const minimumControlGrowth = Math.max(2, Math.ceil(previous.controls / Math.max(expectedCount, 1) * 0.5));
      const finish = result => {
        if (finished) return;
        finished = true;
        clearTimeout(timeout);
        clearTimeout(scheduleTimer);
        clearTimeout(stableTimer);
        observer.disconnect();
        resolve(result);
      };
      const check = () => {
        const current = recordGrowthSnapshot(root);
        if (current.blocks.length > previous.blocks.length) {
          finish({ count: current.blocks.length, confirmed: true });
          return;
        }
        if (current.controls !== lastControlCount) {
          lastControlCount = current.controls;
          clearTimeout(stableTimer);
          stableTimer = undefined;
        }
        if (current.controls - previous.controls >= minimumControlGrowth && !stableTimer) {
          // Some forms append all fields to one shared wrapper instead of
          // creating a separately identifiable record node. Accept a stable,
          // substantial increase in visible controls as the new record.
          stableTimer = setTimeout(() => {
            const settled = recordGrowthSnapshot(root);
            if (settled.blocks.length > previous.blocks.length) {
              finish({ count: settled.blocks.length, confirmed: true });
            } else if (settled.controls - previous.controls >= minimumControlGrowth) {
              finish({ count: expectedCount + 1, confirmed: true });
            } else {
              stableTimer = undefined;
            }
          }, 180);
        }
      };
      const observer = new MutationObserver(() => {
        if (scheduled) return;
        scheduled = true;
        clearTimeout(stableTimer);
        stableTimer = undefined;
        scheduleTimer = setTimeout(() => {
          scheduled = false;
          check();
        }, 40);
      });
      observer.observe(root, { childList: true, subtree: true, attributes: true,
        attributeFilter: ["class", "data-record-index", "data-row-index"] });
      const timeout = setTimeout(() => {
        const current = recordGrowthSnapshot(root);
        finish({ count: expectedCount, confirmed: false, controlIncrease: current.controls - previous.controls });
      }, timeoutMs);
      check();
    });
  }

  async function ensureExperienceRecords(profile, requestedModule) {
    const report = [];
    const modules = REPEATABLE_PROFILE_MODULES.filter(module => Array.isArray(profile[module]) && profile[module].length > 0);
    let available = candidates();
    let eligible = available.filter(item => !item.manualOnly && (item.customWidget || isTextFillTarget(item.element)));
    let contexts = buildModuleContexts(eligible, profile);
    for (const module of modules) {
      const rows = experienceRows(profile, module);
      if (!rows.length) continue;
      const roots = moduleRootsFor(module);
      const moduleItems = eligible.filter(item => moduleForCandidate(item) === module);
      const hasHeading = moduleHeadingNodes(document).some(node => moduleFromLabel(cachedHeadingText(node)) === module);
      if (!roots.length && !hasHeading && !moduleItems.length) continue;
      const root = roots.length === 1 ? roots[0] : null;
      const contextsForModule = [...new Set([...contexts.values()].map(item => item.context).filter(context => context?.module === module))];
      const context = contextsForModule.find(item => item.root === root);
      const countContextRecords = value => {
        if (!value?.fields?.length) return 0;
        return Math.max(1, ...[...value.fieldInfo.values()].map(info => Number(info.recordIndex) || 0));
      };
      let count = countContextRecords(context);
      if (!root) {
        const reason = roots.length > 1 ? "识别到多个模块根" : hasHeading ? "模块根含冲突边界或无法确认" : "页面未识别到模块标题";
        report.push(`${MODULE_LABELS[module] || module}：资料 ${rows.length} 条，页面识别 ${count} 条，新增 0 条；${reason}`);
        continue;
      }
      if (!context) {
        report.push(`${MODULE_LABELS[module] || module}：资料 ${rows.length} 条，页面识别 0 条，新增 0 条；模块内未识别到可填写字段`);
        continue;
      }
      let snapshot = recordGrowthSnapshot(root);
      let added = 0;
      let failure = "";
      while (count < rows.length) {
        const button = addRecordButton(root, module);
        if (!button) { failure = "未找到唯一的模块内新增按钮"; break; }
        const before = snapshot;
        const beforeCount = count;
        button.click();
        const growth = await waitForRecordGrowth(root, before, beforeCount);
        available = candidates();
        eligible = available.filter(item => !item.manualOnly && (item.customWidget || isTextFillTarget(item.element)));
        contexts = buildModuleContexts(eligible, profile);
        const refreshed = [...new Set([...contexts.values()].map(item => item.context).filter(value => value?.module === module))]
          .find(value => value.root === root);
        const refreshedCount = countContextRecords(refreshed);
        snapshot = recordGrowthSnapshot(root);
        const confirmedGrowth = refreshedCount > beforeCount || (growth.confirmed && snapshot.controls > before.controls);
        if (!confirmedGrowth) {
          failure = "点击新增后未确认新记录";
          break;
        }
        count = Math.max(refreshedCount, beforeCount + 1);
        added += 1;
      }
      report.push(`${MODULE_LABELS[module] || module}：资料 ${rows.length} 条，页面识别 ${count} 条，新增 ${added} 条${failure ? `；${failure}` : "；记录数已满足资料条数"}`);
    }
    return report;
  }

  function redactMatchText(value, profile) {
    let text = String(value || "").replace(/\s+/g, " ").trim();
    if (!text) return "";
    const sensitiveValues = [];
    const collect = (item, path = []) => {
      if (Array.isArray(item)) { item.forEach((child, index) => collect(child, [...path, String(index)])); return; }
      if (item && typeof item === "object") { for (const [key, child] of Object.entries(item)) collect(child, [...path, key]); return; }
      if (typeof item !== "string") return;
      const tail = path[path.length - 1] || "";
      const key = /^\d+$/.test(tail) && ["bullets", "links"].includes(path[path.length - 2]) ? path[path.length - 2] : tail;
      const identifying = /name|phone|email|company|school|city|address|id_number|birth_date/i.test(key);
      if (item.trim().length >= 2 && (identifying || item.trim().length >= 4 || /\d{5,}|@|https?:\/\//i.test(item))) sensitiveValues.push(item.trim());
    };
    collect(profile);
    for (const secret of [...new Set(sensitiveValues)].sort((a, b) => b.length - a.length)) {
      if (secret.length >= 3) text = text.split(secret).join("〔内容〕");
    }
    return text
      .replace(/[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}/gi, "〔内容〕")
      .replace(/(?<!\d)(?:\+?86[- ]?)?1[3-9]\d[- ]?\d{4}[- ]?\d{4}(?!\d)/g, "〔内容〕")
      .replace(/\b[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[0-9Xx]\b/g, "〔内容〕")
      .replace(/https?:\/\/\S+/gi, "〔内容〕")
      .replace(/\d{5,}/g, "〔内容〕")
      .slice(0, 100);
  }

  function candidateDescription(mapping, profile) {
    const module = MODULE_LABELS[mapping.section] || "其他资料";
    const key = mapping.key === "name" && mapping.section === "projects" ? "name_project"
      : mapping.key === "name" && mapping.section === "awards" ? "award_name" : mapping.key;
    const meaning = FIELD_MEANINGS[key];
    const customLabel = mapping.path.includes("custom_fields") ? mapping.keys?.[0] : "";
    const field = meaning || (customLabel ? redactMatchText(customLabel, profile) : "其他资料字段");
    const recordPath = /^(education|experience|internships|campus_experience|projects|language_skills|awards)\.(\d+)\./.exec(mapping.path);
    const fieldType = /date|time|month/i.test(key) ? "date"
      : /email/i.test(key) ? "email"
        : /phone/i.test(key) ? "phone" : "text";
    return {
      module: mapping.section || "other",
      field,
      fieldType,
      record: recordPath ? `${recordPath[1]}:${Number(recordPath[2]) + 1}` : "",
      description: `${module}中的${field || "资料字段"}`
    };
  }

  function profileMappings(profile) {
    const result = [];
    const describedKeys = new Set(Object.keys(FIELD_MEANINGS).map(key => key.toLocaleLowerCase().replace(/[_\s-]/g, "")));
    const visit = (value, path = []) => {
      if (Array.isArray(value)) { value.forEach((item, index) => visit(item, [...path, String(index)])); return; }
      if (value && typeof value === "object") { for (const [key, item] of Object.entries(value)) visit(item, [...path, key]); return; }
      if (value === null || value === undefined || String(value).trim() === "") return;
      const key = path[path.length - 1] || "";
      if ((path[0] === "experience" || path[0] === "internships") && key === "summary") {
        const row = profile[path[0]]?.[Number(path[1])];
        const summary = String(value).trim();
        if (String(row?.achievements || "").trim() || !summary) return;
        result.push({ path: `${path[0]}.${path[1]}.achievements`, section: path[0],
          key: "achievements", keys: ["achievements", ...(synonyms.achievements || [])], value: summary });
        return;
      }
      const normalizedKey = key.toLocaleLowerCase().replace(/[_\s-]/g, "");
      const keys = [key.replace(/_/g, " "), ...(synonyms[key] || []), ...(repeatableFieldAliases[path[0]]?.[key] || [])];
      if (["name", "pinyinname", "formername", "firstname", "givenname", "lastname", "familyname", "email", "phone", "birthdate", "website",
        "school", "degree", "major", "educationlevel", "startdate", "enddate", "timerange", "studyform", "courses",
        "researchdirection", "thesis", "gpa", "majorrank", "advisor", "graduationmonth", "company", "title", "role", "summary",
        "project", "bullets", "links", "link", "description", "date", "nameproject",
        "gender", "ethnicity", "politicalstatus", "maritalstatus", "idtype", "idnumber", "age", "nativeplace", "nativeprovince",
        "nativecity", "nativecounty", "registeredprovince", "registeredcity", "registeredcounty", "hukoutype", "currentaddress",
        "city", "preferredlocation", "targetrole", "workyears", "expectedstartdate", "expectedsalary", "relocation", "specialcategory",
        "salary", "achievements", "responsibility", "outcomes", "experiencetype", "worktype", "language", "proficiency", "level",
        "certificate", "score", "awarddate", "foreignlanguage", "languagelevel", "languagescore",
        "listeningspeaking", "readingwriting", "selfevaluation"].includes(normalizedKey) || describedKeys.has(normalizedKey)) {
        const section = path[0];
        result.push({ path: path.join("."), section, key, keys, value });
      }
    };
    visit(profile);
    for (const [id, field] of Object.entries(profile.application_extra?.custom_fields || {})) {
      const customValue = field?.value ?? field?.values?.[String(field.record_index || 0)];
      if (field?.label && customValue !== null && customValue !== undefined && String(customValue).trim()) {
        result.push({ path: `application_extra.custom_fields.${id}`, section: field.module || "application_extra", key: id, keys: [field.label], value: customValue });
      }
    }
    return result;
  }

  function mappingAllowedForModule(module, mapping, label) {
    if (!module) return false;
    if (module === "other") return !REPEATABLE_PROFILE_MODULES.includes(mapping.section);
    const key = mapping.key;
    if (module === "basic") return ["basic", "application_extra"].includes(mapping.section)
      || (mapping.section === "education" && /最高学历|最高学位/.test(label))
      || (mapping.section === "experience" && /最近公司/.test(label));
    if (module === "job_intent") return ["job_intent", "application_extra"].includes(mapping.section)
      || (mapping.section === "experience" && /当前薪资|当前工资/.test(label));
    if (module === "campus_experience") return mapping.section === "campus_experience";
    if (module === "experience") return mapping.section === "experience";
    if (module === "internships") return mapping.section === "internships";
    return mapping.section === module || (mapping.section === "application_extra" && module !== "self_evaluation");
  }

  async function semanticMappings(unmatched, mappings, profile, excludedPaths = new Set(), moduleContexts = null) {
    const candidateRows = [];
    const byId = new Map();
    for (const mapping of mappings) {
      if (excludedPaths.has(mapping.path) || !String(mapping.value ?? "").trim()) continue;
      const id = `r${candidateRows.length}`;
      const descriptor = candidateDescription(mapping, profile);
      candidateRows.push({ id, module: descriptor.module, record: descriptor.record, field: descriptor.field, description: descriptor.description });
      candidateRows[candidateRows.length - 1].field_type = descriptor.fieldType;
      byId.set(id, mapping);
    }
    if (!unmatched.length || !candidateRows.length) return { matches: new Map(), warning: "", candidateCount: 0, validCandidateCount: 0 };

    const fieldRows = unmatched.map((item, index) => {
      const fieldContext = moduleContexts?.get(item.element);
      const section = redactMatchText(fieldContext?.context?.module || sectionFor(item.element), profile);
      const context = `${section} ${item.label}`.trim();
      return {
        id: `f${index}`,
        label: redactMatchText(item.label, profile),
        module: fieldContext?.module || moduleFromLabel(context),
        section,
        control: item.datePicker ? "date" : item.customWidget ? "custom-select" : item.kind,
        record: fieldContext?.recordIndex ? `${fieldContext.module}:${fieldContext.recordIndex}` : ""
      };
    });
    const ambiguousLabels = new Set(["内容", "职责", "简介", "描述", "介绍", "请选择", "年", "月", "年份", "月份"]);
    const safeFieldRows = fieldRows.filter(field => !ambiguousLabels.has(normalizeFieldLabel(field.label)));
    const safeUnmatched = unmatched.filter((item, index) => safeFieldRows.some(field => field.id === `f${index}`));
    if (!safeUnmatched.length) return { matches: new Map(), warning: "字段标签过于笼统，已跳过自动匹配。", candidateCount: 0, validCandidateCount: 0 };
    try {
      const result = await chrome.runtime.sendMessage({ type: "jatSemanticFieldMatch", fields: safeFieldRows, candidates: candidateRows });
      if (!result?.ok || !Array.isArray(result.matches)) return { matches: new Map(), warning: result?.message || "AI 匹配暂不可用，已保留本地匹配结果。", candidateCount: 0, validCandidateCount: 0 };
      const fieldById = new Map(safeUnmatched.map((item, index) => [`f${unmatched.indexOf(item)}`, { item, field: fieldRows[unmatched.indexOf(item)] }]));
      const candidateById = new Map(candidateRows.map(row => [row.id, row]));
      const validEdges = [];
      let candidateCount = 0;
      for (const match of result.matches) {
        const fieldEntry = fieldById.get(match?.field_id);
        if (!fieldEntry || !Array.isArray(match?.candidates)) continue;
        candidateCount += match.candidates.length;
        const { item, field } = fieldEntry;
        for (const candidate of match.candidates) {
          const mapping = byId.get(candidate?.resume_id);
          const descriptor = candidateById.get(candidate?.resume_id);
          const score = Number(candidate?.score);
          if (!mapping || !descriptor || !Number.isFinite(score)) continue;
          const labelText = `${field.section} ${field.label}`;
          if (/父亲|母亲|父母|配偶|子女|兄弟姐妹|亲属|家属/.test(labelText)) continue;
          if (/证书|资格证/.test(labelText)
            && !/(^|\.)(certificates?|language_skills)(\.|$)/i.test(mapping.path)
            && !/certificate/i.test(mapping.key)) continue;
          if (/证书|资格证/.test(labelText) && !safeCertificateName(mapping.value)) continue;
          if (/最高学历/.test(labelText) && /院校|学校/.test(labelText)
            && !(mapping.section === "education" && mapping.key === "school")) continue;
          if (/最高学历/.test(labelText) && /专业/.test(labelText)
            && !(mapping.section === "education" && mapping.key === "major")) continue;
          if (!mappingAllowedForModule(field.module, mapping, `${field.section} ${field.label}`)) continue;
          if (field.control === "date" && descriptor.field_type !== "date") continue;
          const fieldRecord = /^([^:]+):(\d+)$/.exec(field.record || "");
          const profileRecord = /^([^:]+):(\d+)$/.exec(descriptor.record || "");
          const repeatedField = REPEATABLE_PROFILE_MODULES.includes(field.module);
          const repeatedCandidate = REPEATABLE_PROFILE_MODULES.includes(mapping.section);
          if (repeatedField && (!fieldRecord || fieldRecord[1] !== field.module)) continue;
          if (repeatedCandidate && (!profileRecord || profileRecord[1] !== mapping.section)) continue;
          if (repeatedField !== repeatedCandidate) continue;
          if (repeatedField && (profileRecord[1] !== fieldRecord[1] || Number(profileRecord[2]) !== Number(fieldRecord[2]))) continue;
          if (item.element instanceof HTMLSelectElement) {
            const wanted = normalizedOptionText(mapping.value);
            const options = [...item.element.options].filter(option => normalizedOptionText(option.text).includes(wanted));
            if (!wanted || options.length !== 1) continue;
          }
          validEdges.push({ item, mapping, score });
        }
      }
      validEdges.sort((a, b) => b.score - a.score);
      const selected = new Map();
      const usedPaths = new Set();
      for (const edge of validEdges) {
        if (selected.has(edge.item) || usedPaths.has(edge.mapping.path)) continue;
        // Semantic candidates come from profileMappings(), whose value is a
        // resolved scalar. Normalize them to the accessor shape used by local
        // mappings before the shared fill pipeline reads mapping.value(profile).
        selected.set(edge.item, { ...edge.mapping, value: () => edge.mapping.value });
        usedPaths.add(edge.mapping.path);
      }
      return { matches: selected, warning: "", candidateCount, validCandidateCount: validEdges.length };
    } catch { return { matches: new Map(), warning: "AI 匹配暂不可用，已保留本地匹配结果。", candidateCount: 0, validCandidateCount: 0 }; }
  }

  function moduleRootForElement(element, module) {
    if (!module || module === "other") return null;
    let root = null;
    let ancestor = element?.parentElement;
    while (ancestor && ancestor !== document.body) {
      const headings = moduleHeadingNodes(ancestor);
      const modules = headings.map(heading => moduleFromLabel(cachedHeadingText(heading))).filter(value => value !== "other");
      if (modules.includes(module) && new Set(modules).size === 1) root = ancestor;
      else if (root && new Set(modules).size > 1) break;
      ancestor = ancestor.parentElement;
    }
    return root;
  }

  function moduleRootsFor(module) {
    const roots = [];
    const headings = moduleHeadingNodes(document)
      .filter(node => moduleFromLabel(cachedHeadingText(node)) === module);
    for (const heading of headings) {
      let root = null;
      let ancestor = heading.parentElement;
      while (ancestor && ancestor !== document.body) {
        if (ancestor.querySelector("input,textarea,select")) {
          if (!hasConflictingModuleBoundary(ancestor, module, heading)) root = ancestor;
          break;
        }
        ancestor = ancestor.parentElement;
      }
      if (!root) continue;
      if (roots.some(existing => existing === root || existing.contains(root))) continue;
      for (let index = roots.length - 1; index >= 0; index -= 1) if (root.contains(roots[index])) roots.splice(index, 1);
      roots.push(root);
    }
    return roots;
  }

  function buildModuleContexts(available, profile) {
    const contexts = [];
    const modules = [...new Set(moduleHeadingNodes(document)
      .map(node => moduleFromLabel(cachedHeadingText(node))).filter(module => module !== "other"))];
    for (const module of modules) {
      const roots = moduleRootsFor(module);
      if (roots.length !== 1) continue;
      const root = roots[0];
      const fields = available.filter(item => root.contains(item.element));
      if (!fields.length) continue;
      const rows = experienceRows(profile, module);
      const context = { module, root, fields, repeatable: REPEATABLE_PROFILE_MODULES.includes(module), rows, fieldInfo: new Map(), dateGroups: [] };
      if (context.repeatable) buildRecordContexts(context);
      contexts.push(context);
    }

    const assigned = new Map();
    for (const item of available) {
      const containing = contexts.filter(context => context.root.contains(item.element));
      if (containing.length === 1) {
        const context = containing[0];
        const explicitFieldModule = globalThis.JATProfileTaxonomy?.resolveFieldModule(item.label);
        const isGlobalFieldInRecordSection = context.repeatable
          && explicitFieldModule?.module === "basic" && explicitFieldModule.confidence === "high";
        assigned.set(item.element, isGlobalFieldInRecordSection
          ? { module: "basic", recordIndex: "", fieldModuleOverride: true }
          : { ...context.fieldInfo.get(item.element), context, module: context.module });
      } else if (containing.length > 1) {
        assigned.set(item.element, { ambiguous: true, module: "other", recordIndex: "" });
      } else {
        const inferred = moduleForCandidate(item);
        assigned.set(item.element, REPEATABLE_PROFILE_MODULES.includes(inferred)
          ? { ambiguous: true, module: inferred, recordIndex: "" }
          : { module: inferred, recordIndex: "" });
      }
    }
    return assigned;
  }

  function hasConflictingModuleBoundary(root, module, moduleHeading) {
    const headingSelectors = 'h1,h2,h3,h4,h5,h6,legend,[role="heading"],[class*="section-title" i],[class*="sectionTitle"],[class*="block-title" i],[class*="blockTitle"],[class*="form-title" i],[class*="formTitle"],strong';
    const known = moduleHeadingNodes(root).filter(node => moduleFromLabel(cachedHeadingText(node)) !== module);
    if (known.length) return true;
    const targetText = normalizeFieldLabel(cachedHeadingText(moduleHeading));
    const fieldAliases = Object.values(globalThis.JATProfileTaxonomy?.fieldAliases || {}).flat();
    for (const node of root.querySelectorAll(headingSelectors)) {
      if (node === moduleHeading || moduleHeading.contains(node)) continue;
      if (node.querySelector("input,textarea,select") || node.childElementCount > 1) continue;
      const text = textWithoutControls(node).replace(/\s+/g, " ").trim();
      if (!text || text.length > 60 || normalizeFieldLabel(text) === targetText) continue;
      if (globalThis.JATProfileTaxonomy?.fieldAliasMatches(text, fieldAliases)) continue;
      const resolved = globalThis.JATProfileTaxonomy?.resolveModule(text);
      if (resolved?.confidence === "high" || resolved?.confidence === "fuzzy" || node.matches("h1,h2,h3,h4,h5,h6,legend,[role=heading],strong,[class*='title' i]")) return true;
    }
    return false;
  }

  function buildRecordContexts(context) {
    const { root, fields, rows } = context;
    if (!rows.length) return;
    const blocks = reliableRecordBlocks(root);
    const useBlocks = blocks.length > 1 && blocks.length <= rows.length;
    for (const item of fields) {
      const indexed = item.element.closest?.("[data-record-index], [data-row-index]");
      const explicit = indexed?.getAttribute("data-record-index") ?? indexed?.getAttribute("data-row-index");
      if (explicit !== null && explicit !== undefined && /^\d{1,2}$/.test(explicit)) {
        context.fieldInfo.set(item.element, { recordIndex: Number(explicit) + 1, recordSource: "页面记录索引" });
        continue;
      }
    }

    const visibleDates = fields.filter(item => isDateComponent(item.element));
    const dateGroups = collectDateGroups(root, visibleDates);
    context.dateGroups = dateGroups;
    dateGroups.forEach((group, index) => {
      const recordIndex = index + 1;
      for (let component = 0; component < group.controls.length; component += 1) {
        const element = group.controls[component].element;
        const existing = context.fieldInfo.get(element);
        context.fieldInfo.set(element, {
          ...existing, module: context.module, recordIndex: existing?.recordIndex || recordIndex,
          recordSource: existing?.recordSource || "模块内日期组顺序", dateGroup: group, dateComponent: component
        });
      }
    });

    const byLabel = new Map();
    for (const item of fields) {
      if (context.fieldInfo.get(item.element)?.recordIndex) continue;
      const label = normalizeFieldLabel(item.label);
      if (!label || isDateComponent(item.element)) continue;
      const list = byLabel.get(label) || [];
      list.push(item);
      byLabel.set(label, list);
    }
    for (const occurrences of byLabel.values()) {
      if (occurrences.length < 2) continue;
      occurrences.forEach((item, index) => {
        if (index < rows.length) context.fieldInfo.set(item.element, { recordIndex: index + 1, recordSource: "模块内同名字段顺序" });
      });
    }
    if (useBlocks) {
      for (const item of fields) {
        if (context.fieldInfo.get(item.element)?.recordIndex) continue;
        const containing = blocks.filter(block => block === item.element || block.contains(item.element));
        if (containing.length === 1) context.fieldInfo.set(item.element, {
          recordIndex: blocks.indexOf(containing[0]) + 1, recordSource: "页面记录区块"
        });
      }
    }
    for (const item of fields) {
      if (context.fieldInfo.has(item.element)) continue;
      // A single visible record belongs to the first profile row. Multiple rows
      // require structural or repeated-field evidence before assigning an index.
      if (rows.length === 1) context.fieldInfo.set(item.element, { recordIndex: 1, recordSource: "模块内唯一记录" });
      else context.fieldInfo.set(item.element, { recordIndex: "", ambiguous: true });
    }
  }

  function reliableRecordBlocks(root) {
    const indexed = [...root.querySelectorAll("[data-record-index], [data-row-index]")]
      .filter(node => node.querySelectorAll("input,textarea,select").length > 0);
    if (indexed.length) return indexed.filter(node => !indexed.some(other => other !== node && node.contains(other)));
    const semantic = [...root.querySelectorAll("[data-record], fieldset, [class]")]
      .filter(node => isSemanticRecordCard(node) && node.querySelectorAll("input,textarea,select").length > 0);
    return semantic.filter(node => !semantic.some(other => other !== node && node.contains(other)));
  }

  function isDateComponent(element) {
    return Boolean(dateUnit(element));
  }

  function collectDateGroups(root, dateFields) {
    const groups = [];
    for (const item of dateFields) {
      let ancestor = item.element.parentElement;
      let group = null;
      while (ancestor && ancestor !== root.parentElement) {
        const controls = [...ancestor.querySelectorAll("input,select")].filter(isDateComponent).filter(isVisibleField);
        if (controls.length === 4) {
          const branches = new Set(controls.map(control => {
            let branch = control;
            while (branch.parentElement && branch.parentElement !== ancestor) branch = branch.parentElement;
            return branch;
          }));
          const hasTimeLabel = /(?:起止|入学|就读|任职|实习|工作|项目|开始|结束).{0,6}(?:时间|日期)|(?:时间|日期).{0,6}(?:范围|起止)/.test(textWithoutControls(ancestor));
          const controlsAreDirectChildren = controls.every(control => control.parentElement === ancestor);
          if (branches.size === 1 || controlsAreDirectChildren || hasTimeLabel) {
            group = controls.map(element => dateFields.find(candidate => candidate.element === element)).filter(Boolean);
            break;
          }
          break;
        }
        if (ancestor === root) break;
        ancestor = ancestor.parentElement;
      }
      if (!group || group.length !== 4) continue;
      if (!groups.some(existing => existing.root === ancestor)) groups.push({ root: ancestor, controls: group });
    }
    if (groups.length) return groups.sort((left, right) => {
      const relation = left.root.compareDocumentPosition(right.root);
      return relation & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1;
    });
    return groups;
  }

  function recordHint(element, resolvedModule = "") {
    const targetModule = resolvedModule || moduleForCandidate({ element, label: labelFor(element) });
    if (!REPEATABLE_PROFILE_MODULES.includes(targetModule)) return "";
    const row = element?.closest?.("[data-record-index], [data-row-index]");
    const value = row?.getAttribute("data-record-index") || row?.getAttribute("data-row-index") || "";
    if (/^\d{1,2}$/.test(value)) return String(Number(value) + 1);
    const card = element?.closest?.("[data-record], fieldset") || (() => {
      let node = element;
      while (node && !isSemanticRecordCard(node)) node = node.parentElement;
      return node;
    })();
    const parent = card?.parentElement;
    if (card && parent) {
      const signature = `${card.tagName}|${String(card.className || "").trim()}`;
      const siblings = [...parent.children].filter(node =>
        `${node.tagName}|${String(node.className || "").trim()}` === signature
        && node.querySelectorAll("input,textarea,select").length > 0);
      const index = siblings.indexOf(card);
      if (siblings.length > 1 && index >= 0) return String(index + 1);
    }
    let ancestor = element;
    while (ancestor?.parentElement) {
      const parent = ancestor.parentElement;
      const signature = `${ancestor.tagName}|${String(ancestor.className || "").trim()}`;
      const structural = new Set(["SECTION", "FORM", "MAIN", "BODY", "HTML"]);
      const peers = [...parent.children].filter(node =>
        `${node.tagName}|${String(node.className || "").trim()}` === signature
        && !structural.has(node.tagName)
        && node.querySelectorAll("input,textarea,select").length >= 3);
      if (peers.length > 1 && peers.includes(ancestor)) {
        const sameModulePeers = peers.filter(node => {
          const control = node.querySelector("input,textarea,select");
          return control && moduleForCandidate({ element: control, label: labelFor(control) }) === targetModule;
        });
        if (sameModulePeers.length > 1 && sameModulePeers.includes(ancestor)) {
          return String(sameModulePeers.indexOf(ancestor) + 1);
        }
      }
      ancestor = parent;
    }
    if (REPEATABLE_PROFILE_MODULES.includes(targetModule)) {
      const moduleRoot = moduleRootForElement(element, targetModule);
      if (!moduleRoot) return "";
      const dateControls = [...moduleRoot.querySelectorAll('input[placeholder="年"], input[placeholder="月"], select[aria-label*="年"], select[aria-label*="月"]')]
        .filter(isVisibleField);
      if (dateControls.includes(element)) {
        const rangeGroups = [];
        for (const control of dateControls) {
          let node = control;
          let range = null;
          while (node && node !== moduleRoot) {
            const controls = [...node.querySelectorAll('input[placeholder="年"], input[placeholder="月"], select[aria-label*="年"], select[aria-label*="月"]')]
              .filter(isVisibleField);
            if (controls.length === 4) { range = node; break; }
            node = node.parentElement;
          }
          if (range && !rangeGroups.includes(range)) rangeGroups.push(range);
        }
        let range = element;
        while (range && range !== moduleRoot) {
          const controls = [...range.querySelectorAll('input[placeholder="年"], input[placeholder="月"], select[aria-label*="年"], select[aria-label*="月"]')]
            .filter(isVisibleField);
          if (controls.length === 4) break;
          range = range.parentElement;
        }
        const rangeIndex = rangeGroups.indexOf(range);
        if (rangeGroups.length > 1 && rangeIndex >= 0) return String(rangeIndex + 1);
        return "";
      }
      const normalizedLabel = normalizeFieldLabel(labelFor(element));
      if (normalizedLabel && !["年", "月"].includes(normalizedLabel)) {
        const sameLabelControls = [...moduleRoot.querySelectorAll(FILLABLE_TARGET_SELECTOR)]
          .filter(control => isVisibleField(control) && normalizeFieldLabel(labelFor(control)) === normalizedLabel);
        const occurrence = sameLabelControls.indexOf(element);
        if (sameLabelControls.length > 1 && occurrence >= 0) return String(occurrence + 1);
      }
      const blocks = recordBlocks(moduleRoot);
      const containing = blocks.filter(block => block === element || block.contains(element));
      if (blocks.length > 1 && containing.length === 1) return String(blocks.indexOf(containing[0]) + 1);
    }
    return "";
  }

  function isVisibleField(element) {
    const phoenixWidget = element.closest?.('[class*="phoenix-select"]');
    if ((!element.getClientRects().length && !phoenixWidget?.getClientRects().length)
      || element.closest?.('[hidden], [aria-hidden="true"]')) return false;
    const view = element.ownerDocument?.defaultView;
    const style = view?.getComputedStyle?.(element);
    const visibleStyle = !style || (style.display !== "none" && style.visibility !== "hidden" && style.visibility !== "collapse"
      && Number(style.opacity || 1) > 0.01);
    // Phoenix dropdowns keep a visually hidden input inside a visible custom
    // control. Count that input so the field is not lost during page scanning.
    return visibleStyle || Boolean(phoenixWidget?.getClientRects().length);
  }

  function matchMapping(label, profile, mappings, occurrences = new Map(), moduleHint = "", recordIndexHint = "") {
    const normalized = normalizeFieldLabel(label);
    if (/期待线下面试城市/.test(normalized) || /期待工作地点.{0,8}排序/.test(normalized)) return null;
    // Never infer a relative's personal details from the candidate's own profile.
    if (/父亲|母亲|父母|配偶|子女|兄弟姐妹|亲属|家属|受雇于本公司/.test(normalized)) return null;
    if (/专业\s*(属于|类别)/.test(normalized)) return null;
    const certificateField = /证书|资格证/.test(normalized);
    const highestSchoolField = /最高学历/.test(normalized) && /院校|学校/.test(normalized);
    const highestMajorField = /最高学历/.test(normalized) && /专业/.test(normalized);
    const detectedModule = moduleHint || moduleFromLabel(normalized);
    const sectionPath = detectedModule === "other" ? "" : detectedModule;
    const scopedShortKeys = ({
      internships: { "内容": "achievements", "工作职责": "achievements" },
      projects: { "职责": "responsibility", "项目职责": "responsibility", "项目描述": "summary" },
      language_skills: {
        "掌握程度": ["proficiency", "level"], "熟练程度": ["proficiency", "level"],
        "听说": ["listening_speaking"], "听说能力": ["listening_speaking"],
        "读写": ["reading_writing"], "读写能力": ["reading_writing"]
      },
      self_evaluation: { "简介": "self_evaluation" }
    })[sectionPath]?.[normalized];
    if (scopedShortKeys) {
      const preferredKeys = Array.isArray(scopedShortKeys) ? scopedShortKeys : [scopedShortKeys];
      if (sectionPath === "self_evaluation" && preferredKeys[0] === "self_evaluation") {
        const staticMapping = fields.find(mapping => mapping.keys.includes("简介") && String(mapping.value(profile) || "").trim());
        return staticMapping || null;
      }
      let scoped = mappings.filter(mapping => mapping.section === sectionPath && preferredKeys.includes(mapping.key)
        && String(mapping.value || "").trim());
      if (!scoped.length) return null;
      const recordIndexes = [...new Set(scoped.map(mapping => Number(/^[^.]+\.(\d+)\./.exec(mapping.path)?.[1])).filter(Number.isFinite))];
      if (recordIndexes.length > 1) {
        if (!recordIndexHint) return null;
        scoped = scoped.filter(mapping => Number(/^[^.]+\.(\d+)\./.exec(mapping.path)?.[1]) + 1 === Number(recordIndexHint));
      }
      const selected = preferredKeys.map(key => scoped.find(mapping => mapping.key === key)).find(Boolean);
      if (!selected) return null;
      const onlyIndex = Number(/^[^.]+\.(\d+)\./.exec(selected.path)?.[1]);
      if (recordIndexHint && Number.isFinite(onlyIndex) && onlyIndex + 1 !== Number(recordIndexHint)) return null;
      return { ...selected, value: () => selected.value };
    }
    if (new Set(["内容", "职责", "简介", "描述", "介绍", "请选择"]).has(normalized)) return null;
    const directCandidates = fields.filter(mapping => {
      if (certificateField && !mapping.keys.some(key => /证书名称|资格证/.test(key))) return false;
      if (highestSchoolField && !mapping.keys.some(key => /最高学历.*(院校|学校)/.test(key))) return false;
      if (highestMajorField && !mapping.keys.some(key => /最高学历.*专业/.test(key))) return false;
      // “专业属于/专业类别” is a classification question, not the candidate's major.
      if (mapping.keys.includes("专业") && /专业\s*(属于|类别)/.test(normalized)) return false;
      if (sectionPath && mapping.sections && !mapping.sections.includes(sectionPath)) return false;
      return mapping.keys.some(key => globalThis.JATProfileTaxonomy?.fieldAliasMatches(normalized, [key])
        || normalized.includes(normalizeFieldLabel(key))) && String(mapping.value(profile) || "").trim();
    });
    const exactDirect = directCandidates.filter(mapping => mapping.keys.some(key => normalizeFieldLabel(key) === normalized));
    const direct = exactDirect.length ? exactDirect : directCandidates;
    const recordModules = new Set(["education", "experience", "internships", "campus_experience", "projects", "language_skills", "awards"]);
    if (/\b(first|given|last|family|sur)\s+name\b/.test(normalized)) {
      return direct.find(mapping => mapping.keys.some(key => /first name|given name|last name|family name|surname/.test(key))) || null;
    }
    if (direct.length || recordModules.has(sectionPath)) {
      const orderedDirect = direct.sort((a, b) => Math.max(...b.keys.map(key => key.length)) - Math.max(...a.keys.map(key => key.length)));
      if (recordModules.has(sectionPath)) {
        // Resolve aliases against the active module's profile paths. Some
        // schema fields (such as repeated-record titles) have no static alias,
        // so mapping candidates must also be considered directly.
        const selectedAlias = orderedDirect[0]?.keys
          .filter(key => globalThis.JATProfileTaxonomy?.fieldAliasMatches(normalized, [key])
            || normalized.includes(normalizeFieldLabel(key)))
          .sort((a, b) => b.length - a.length)[0];
        const recordCandidates = mappings.filter(mapping => mapping.section === sectionPath
          && mapping.keys.some(key => globalThis.JATProfileTaxonomy?.fieldAliasMatches(normalized, [key])
            || normalized.includes(normalizeFieldLabel(key)))
          && String(mapping.value || "").trim());
        const distinctPaths = [...new Map(recordCandidates.map(mapping => [mapping.path, mapping])).values()];
        const recordIndexes = [...new Set(distinctPaths
          .map(mapping => Number(/^[^.]+\.(\d+)\./.exec(mapping.path)?.[1]))
          .filter(Number.isFinite))];
        if (recordIndexes.length > 1) {
          if (!recordIndexHint) return null;
          const scoped = distinctPaths.filter(mapping => Number(/^[^.]+\.(\d+)\./.exec(mapping.path)?.[1]) + 1 === Number(recordIndexHint));
          return scoped.length === 1 ? { ...scoped[0], keys: [selectedAlias || scoped[0].key], value: () => scoped[0].value } : null;
        }
        if (distinctPaths.length === 1) {
          const only = distinctPaths[0];
          const onlyIndex = Number(/^[^.]+\.(\d+)\./.exec(only.path)?.[1]);
          if (recordIndexHint && Number.isFinite(onlyIndex) && onlyIndex + 1 !== Number(recordIndexHint)) return null;
          return { ...only, keys: [selectedAlias || only.key], value: () => only.value };
        }
        return null;
      }
      return orderedDirect[0] || null;
    }
    const scopedMappings = sectionPath ? mappings.filter(mapping => {
      if (mapping.section === sectionPath) return true;
      if (sectionPath === "basic") return mapping.section === "basic" || mapping.section === "application_extra"
        || (mapping.section === "education" && /最高学历|最高学位/.test(normalized));
      if (sectionPath === "job_intent") return mapping.section === "job_intent" || mapping.section === "application_extra";
      if (sectionPath === "self_evaluation") return mapping.section === "self_evaluation" || mapping.section === "application_extra";
      if (sectionPath === "campus_experience" || sectionPath === "experience" || sectionPath === "internships") return mapping.section === sectionPath;
      return false;
    }) : mappings;
    const candidates = scopedMappings.flatMap(mapping => mapping.keys.map(key => ({ mapping, key: key.toLocaleLowerCase() })))
      .filter(item => !certificateField || /(^|\.)(certificates?|language_skills)(\.|$)/i.test(item.mapping.path)
        || /certificate/i.test(item.mapping.key))
      .filter(item => !highestSchoolField || item.mapping.section === "education" && item.mapping.key === "school")
      .filter(item => !highestMajorField || item.mapping.section === "education" && item.mapping.key === "major")
      .filter(item => item.key.length > 1 && normalized.includes(item.key))
      .sort((a, b) => b.key.length - a.key.length);
    if (!candidates.length) return null;
    const longest = candidates.filter(item => item.key === candidates[0].key);
    const family = mapping => mapping.path.replace(/\.\d+(?=\.)/g, ".#");
    const families = [...new Set(longest.map(item => family(item.mapping)))];
    if (families.length > 1) return null;
    const uniqueMappings = [...new Map(longest.map(item => [item.mapping.path, item.mapping])).values()]
      .sort((a, b) => Number(a.path.match(/\.(\d+)\./)?.[1] || 0) - Number(b.path.match(/\.(\d+)\./)?.[1] || 0));
    const recordIndexes = [...new Set(uniqueMappings.map(mapping => Number(/^[^.]+\.(\d+)\./.exec(mapping.path)?.[1])).filter(Number.isFinite))];
    if (recordIndexes.length > 1) {
      if (!recordIndexHint) return null;
      const scoped = uniqueMappings.filter(mapping => Number(/^[^.]+\.(\d+)\./.exec(mapping.path)?.[1]) + 1 === Number(recordIndexHint));
      return scoped.length === 1 ? { ...scoped[0], keys: [candidates[0].key], value: () => scoped[0].value } : null;
    }
    if (recordIndexHint && uniqueMappings.length === 1) {
      const index = Number(/^[^.]+\.(\d+)\./.exec(uniqueMappings[0].path)?.[1]);
      if (Number.isFinite(index) && index + 1 !== Number(recordIndexHint)) return null;
    }
    const group = `${families[0]}:${candidates[0].key}`;
    const occurrence = occurrences.get(group) || 0;
    occurrences.set(group, occurrence + 1);
    // Never reuse the last profile record for an additional repeated field.
    // If the DOM exposes more same-label controls than distinct profile paths,
    // their record ownership is unknown and the extra control stays unmatched.
    if (occurrence >= uniqueMappings.length) return null;
    const selected = uniqueMappings[occurrence];
    return { ...selected, keys: [candidates[0].key], value: () => selected.value };
  }

  const CONTROL_SELECTOR = 'input, textarea, select, [contenteditable="true"], [role="textbox"], [role="combobox"], [role="listbox"], [role="radio"], [role="checkbox"]';

  function walkRoots(root = document) {
    const elements = new Set();
    const visit = node => {
      if (!node?.querySelectorAll) return;
      for (const element of node.querySelectorAll(CONTROL_SELECTOR)) elements.add(element);
      for (const element of node.querySelectorAll("*")) {
        if (element.shadowRoot) visit(element.shadowRoot);
      }
    };
    visit(root);
    return [...elements];
  }

  function isTextFillTarget(element) {
    const tag = element?.tagName?.toLowerCase();
    const type = String(element?.getAttribute?.("type") || "text").toLowerCase();
    if (tag === "input") return !["hidden", "radio", "checkbox", "file", "button", "submit", "reset", "image"].includes(type);
    return tag === "textarea" || tag === "select" || element?.getAttribute?.("contenteditable") === "true"
      || element?.getAttribute?.("role") === "textbox";
  }

  function isManualControl(element) {
    const tag = element?.tagName?.toLowerCase();
    const type = String(element?.getAttribute?.("type") || "").toLowerCase();
    const role = element?.getAttribute?.("role");
    return (tag === "input" && ["radio", "checkbox", "file"].includes(type)) || ["radio", "checkbox"].includes(role);
  }

  function candidates() {
    // Recruitment systems often use browser input types beyond the common
    // text/email/tel set (for example, type=week or vendor-specific widgets).
    // Scan every editable input and exclude controls that are never fillable.
    return walkRoots().filter(element => {
      if (!isTextFillTarget(element) && !isManualControl(element)
        && !["combobox", "listbox"].includes(element.getAttribute("role"))) return false;
      const composite = element.closest?.('[role="combobox"], [role="listbox"]');
      return !composite || composite === element || !["input", "textarea"].includes(element.tagName?.toLowerCase());
    })
      .filter(element => isVisibleField(element) && !element.disabled
        && element.getAttribute("aria-disabled") !== "true")
      .map(element => {
        const placeholder = element.getAttribute("placeholder") || "";
      const widget = element.closest?.('[role="combobox"], [role="listbox"], [class*="phoenix-select"], [class*="Select-container"], [class*="Dropdown-container"], [class*="tag-container"]');
        const selectPlaceholder = /^(请选择|选择|select|choose)(\s|$)/i.test(placeholder.trim());
        const datePicker = element.readOnly && /日期|年月/.test(placeholder);
        const customWidget = !datePicker && (Boolean(widget) || selectPlaceholder || element.matches?.('[role="combobox"], [role="listbox"]'));
        const label = labelFor(element);
        const widgetText = String(widget?.innerText || element.parentElement?.innerText || "").trim();
        const countryDialCode = customWidget && /^\+\d{1,4}$/.test(widgetText) && /phone|手机|电话/i.test(label);
        const manualOnly = ((element.readOnly || element.getAttribute("aria-readonly") === "true") && !datePicker && !customWidget) || countryDialCode
          || isManualControl(element);
        return { element, label, kind: element.getAttribute("role") || element.type || element.tagName.toLowerCase(), manualOnly, customWidget, datePicker };
      });
  }

  function dateUnit(element) {
    const text = [element?.getAttribute?.("placeholder"), element?.getAttribute?.("aria-label"),
      element?.getAttribute?.("name"), element?.getAttribute?.("data-unit")].filter(Boolean).join(" ").toLowerCase();
    const year = /年|year|yyyy/.test(text);
    const month = /月|month|mm/.test(text);
    if (year === month) return "";
    return year ? "year" : "month";
  }

  function dateComponent(element, value) {
    const unit = dateUnit(element);
    if (!unit) return value;
    const text = String(value || "").trim();
    const yearMatch = /(?:^|\D)((?:19|20)\d{2})(?=\D|$)/.exec(text);
    if (!yearMatch) return "";
    if (unit === "year") return `${yearMatch[1]}年`;
    const remainder = text.slice(yearMatch.index + yearMatch[0].length);
    const monthMatch = /(?:^|\D)(1[0-2]|0?[1-9])(?=\D|$)/.exec(remainder);
    // A year-only profile date represents January when filling separate
    // year/month controls. Keeping the month empty makes the form report a
    // partial date even though the profile intentionally stores only a year.
    return monthMatch ? `${Number(monthMatch[1])}月` : "1月";
  }

  function dateOrdinal(value) {
    const match = /(?:^|\D)((?:19|20)\d{2})(?:[-/.年]\s*(1[0-2]|0?[1-9]))?/.exec(String(value || "").trim());
    if (!match) return null;
    return Number(match[1]) * 12 + Number(match[2] || 1) - 1;
  }

  function diagnosticRecordIndex(fieldContext) {
    const index = Number(fieldContext?.recordIndex);
    return Number.isInteger(index) && index > 0 ? index - 1 : "";
  }

  function groupedDateMapping(item, mappings, moduleHint, warnings, fieldContext = null) {
    if (!dateUnit(item.element)) return null;
    const warn = reason => {
      warnings?.set(item.element, reason);
      return null;
    };
    const label = normalizeFieldLabel(item.label);
    const rangeControls = fieldContext?.dateGroup?.controls?.map(control => control.element) || [];
    const controlIndex = rangeControls.indexOf(item.element);
    if (rangeControls.length !== 4 || controlIndex < 0) {
      return warn("时间控件顺序无法确认，已跳过自动填写");
    }
    const sequence = rangeControls.map(dateUnit);
    if (sequence.join(",") !== "year,month,year,month") return warn("时间控件顺序无法确认，已跳过自动填写");
    const groupRecordIndex = fieldContext?.recordIndex || "";
    if (!groupRecordIndex) return warn("无法确认这组时间所属的经历记录，已跳过自动填写");
    const fieldKey = controlIndex < 2 ? "start_date" : "end_date";
    const scoped = mappings.filter(mapping => mapping.section === moduleHint && mapping.key === fieldKey
      && String(mapping.value || "").trim());
    if (!scoped.length) return warn("资料中没有对应的开始或结束时间");
    let selected;
    if (scoped.length > 1) {
      if (!groupRecordIndex) return warn("无法确认这组时间所属的经历记录，已跳过自动填写");
      const indexed = scoped.filter(mapping => Number(/^[^.]+\.(\d+)\./.exec(mapping.path)?.[1]) + 1 === Number(groupRecordIndex));
      if (indexed.length !== 1) return warn("无法唯一对应这组时间所属的经历记录，已跳过自动填写");
      selected = indexed[0];
    } else {
      selected = scoped[0];
      const onlyIndex = Number(/^[^.]+\.(\d+)\./.exec(selected.path)?.[1]);
      if (groupRecordIndex && Number.isFinite(onlyIndex) && onlyIndex + 1 !== Number(groupRecordIndex)) {
        return warn("时间记录序号与资料不一致，已跳过自动填写");
      }
    }
    const pathMatch = /^([^.]+)\.(\d+)\.(?:start_date|end_date)$/.exec(selected.path);
    if (pathMatch) {
      const sameRecord = mappings.filter(mapping => mapping.section === moduleHint
        && new RegExp(`^${pathMatch[1]}\\.${pathMatch[2]}\\.(?:start_date|end_date)$`).test(mapping.path));
      const startValue = sameRecord.find(mapping => mapping.key === "start_date")?.value;
      const endValue = sameRecord.find(mapping => mapping.key === "end_date")?.value;
      const start = dateOrdinal(startValue);
      const end = dateOrdinal(endValue);
      if (start !== null && end !== null && start > end) return warn("资料中的开始时间晚于结束时间，已跳过自动填写");
    }
    return { ...selected, value: () => selected.value };
  }

  function mappingForCandidate(item, profile, mappings, occurrences, dateGroups, dateWarnings, moduleContexts = null) {
    const fieldContext = moduleContexts?.get(item.element);
    if (fieldContext?.ambiguous) return null;
    const module = fieldContext?.module || moduleForCandidate(item);
    const recordIndex = fieldContext?.recordIndex || recordHint(item.element, module);
    if (REPEATABLE_PROFILE_MODULES.includes(module) && !recordIndex) return null;
    const dateMapping = groupedDateMapping(item, mappings, module, dateWarnings, fieldContext);
    if (dateMapping) return dateMapping;
    if (dateWarnings?.has(item.element)) return null;
    const dateGroup = item.element.closest?.('[class*="month-range-select"]');
    if (dateGroup && dateGroups.has(dateGroup)) return dateGroups.get(dateGroup);
    const dateLabel = normalizeFieldLabel(item.label);
    const datePlaceholder = String(item.element?.getAttribute?.("placeholder") || "").trim();
    if (!dateGroup && !["年", "月"].includes(datePlaceholder)
      && /^(起止时间|起止日期|就读时间|教育时间|任职时间|实习时间|工作时间|时间范围)$/.test(dateLabel)) return null;
    const mapping = matchMapping(item.label, profile, mappings, occurrences, module, recordIndex);
    if (dateGroup && mapping) dateGroups.set(dateGroup, mapping);
    return mapping;
  }

  function waitForCandidates(timeoutMs = 10000) {
    return new Promise(resolve => {
      let finished = false;
      let scheduled = false;
      let observer;
      const timeout = setTimeout(finish, timeoutMs);
      function finish() {
        if (finished) return;
        finished = true;
        clearTimeout(timeout);
        observer?.disconnect();
        resolve();
      }
      const check = () => {
        scheduled = false;
        if (candidates().length) finish();
      };
      observer = new MutationObserver(() => {
        if (scheduled) return;
        scheduled = true;
        setTimeout(check, 100);
      });
      observer.observe(document.documentElement, { childList: true, subtree: true, attributes: true,
        attributeFilter: ["class", "style", "hidden", "aria-hidden"] });
      check();
    });
  }

  function setNativeValue(element, value) {
    const proto = element instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype
      : element instanceof HTMLSelectElement ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
    const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
    setter?.call(element, value);
    element.dispatchEvent(new Event("input", { bubbles: true }));
    element.dispatchEvent(new Event("change", { bubbles: true }));
  }

  function currentValue(element) {
    const selected = element.closest?.('[class*="Select-container"], [role="combobox"]');
    const selectedText = selected ? [...selected.querySelectorAll('[class*="Tag-text"], [class*="display-value"], [class*="singleValue"], [class*="selected-value"], [class*="selection-item"]')]
      .map(item => item.innerText || item.textContent || "").filter(Boolean).join(" ") : "";
    return [element.value, element.isContentEditable ? element.textContent : "", selectedText].filter(Boolean).join(" ").trim();
  }

  function hasMeaningfulCurrentValue(element) {
    return !isCollectionPlaceholder(currentValue(element));
  }

  function dateComponentValueForFill(item, dateGroupInitialYears = null) {
    const value = currentValue(item.element);
    const component = item.fieldContext?.dateComponent;
    const group = item.fieldContext?.dateGroup;
    if (isCollectionPlaceholder(value)) return "";
    if (![1, 3].includes(component) || !group || jatUserInteractedControls.has(item.element)) return value;
    if (!new Set(["1", "01", "1月"]).has(normalizeFieldLabel(value))) return value;
    const yearControl = group.controls[component - 1]?.element;
    // Some career forms initialize a month picker to January before the user
    // has selected a date. Treat that sentinel as empty only while its year is
    // empty and the month input has not received trusted user interaction.
    const initialYear = dateGroupInitialYears?.get(group)?.[component - 1];
    if (yearControl && !(initialYear ?? currentValue(yearControl))) return "";
    return value;
  }

  function isCollectionPlaceholder(value) {
    const text = String(value || "").trim();
    return !text || /^(?:年|月|请选择.*|选择|select(?:\s+.*)?|choose(?:\s+.*)?|请输入.*|请填写.*|输入.*)$/i.test(text);
  }

  function valueForCollection(element) {
    if (element instanceof HTMLSelectElement) return element.selectedOptions?.[0]?.textContent?.trim() || "";
    if (element.isContentEditable) return String(element.textContent || "").trim();
    const ownValue = String(element.value || "").trim();
    if (!isCollectionPlaceholder(ownValue)) return ownValue;
    const widget = element.closest?.('[role="combobox"], .ant-select, [class*="Select-container"], [class*="select-container"]');
    if (!widget) return "";
    const selectedNodes = [...widget.querySelectorAll(
      '[aria-selected="true"], .ant-select-selection-item, [class*="Tag-text"], [class*="display-value"], [class*="singleValue"], [class*="selected-value"]'
    )].filter(node => node !== element && !node.querySelector("input,textarea,select"));
    const selectedText = [...new Set(selectedNodes.map(node => String(node.innerText || node.textContent || "").trim())
      .filter(value => !isCollectionPlaceholder(value)))].join("、");
    return selectedText;
  }

  function normalizedProfileValue(value) {
    return String(value || "").normalize("NFKC").toLocaleLowerCase().replace(/[\s\u3000\p{P}\p{S}]/gu, "");
  }

  function markJatFilled(element) {
    jatFilledControls.add(element);
    try { element.setAttribute("data-jat-filled-from-profile", "true"); } catch (_) { }
  }

  function selectedValueForTarget(values, targetLabel) {
    if (!Array.isArray(values) || !values.length) return null;
    if (values.length === 1) return values[0];
    const normalizedLabel = String(targetLabel || "").toLocaleLowerCase();
    const ranked = values.map(value => {
      const terms = [value?.label, ...(value?.keys || [])].filter(Boolean)
        .map(term => String(term).toLocaleLowerCase().trim()).filter(Boolean);
      const score = Math.max(0, ...terms.filter(term => normalizedLabel.includes(term) || term.includes(normalizedLabel))
        .map(term => term.length));
      return { value, score };
    }).filter(item => item.score > 0).sort((a, b) => b.score - a.score);
    if (!ranked.length || (ranked[1] && ranked[0].score === ranked[1].score)) return null;
    return ranked[0].value;
  }

  function normalizedOptionText(value) {
    return String(value || "").toLocaleLowerCase().replace(/[\s\u3000\p{P}\p{S}]/gu, "");
  }

  function optionTextAliases(value, element) {
    const aliases = [normalizedOptionText(value)];
    const unit = dateUnit(element);
    const text = String(value || "").trim();
    if (unit === "year") {
      const year = /((?:19|20)\d{2})年?/.exec(text)?.[1];
      if (year) aliases.push(normalizedOptionText(year));
    } else if (unit === "month") {
      const month = /^(1[0-2]|0?[1-9])月?$/.exec(text)?.[1];
      if (month) {
        const number = String(Number(month));
        aliases.push(normalizedOptionText(number), normalizedOptionText(number.padStart(2, "0")));
      }
    }
    if (/性别/.test(normalizeFieldLabel(labelFor(element)))) {
      const genderKey = normalizedOptionText(text);
      const variants = {
        "男": ["男", "男性", "男生", "male", "m"], "男性": ["男", "男性", "男生", "male", "m"],
        "男生": ["男", "男性", "男生", "male", "m"], "male": ["男", "男性", "男生", "male", "m"], "m": ["男", "男性", "男生", "male", "m"],
        "女": ["女", "女性", "女生", "female", "f"], "女性": ["女", "女性", "女生", "female", "f"],
        "女生": ["女", "女性", "女生", "female", "f"], "female": ["女", "女性", "女生", "female", "f"], "f": ["女", "女性", "女生", "female", "f"]
      };
      for (const variant of variants[genderKey] || []) aliases.push(normalizedOptionText(variant));
    }
    return [...new Set(aliases.filter(Boolean))];
  }

  function customOptionRoots(control) {
    const roots = [];
    const root = control?.getRootNode?.() || document;
    for (const attribute of ["aria-controls", "aria-owns"]) {
      for (const id of String(control?.getAttribute?.(attribute) || "").split(/\s+/).filter(Boolean)) {
        const owner = root.getElementById?.(id) || document.getElementById(id);
        if (owner && isVisibleField(owner)) roots.push(owner);
      }
    }
    const controlScope = control?.closest?.('[role="combobox"], [aria-haspopup="listbox"], [aria-haspopup="menu"]');
    if (controlScope) {
      for (const popup of controlScope.querySelectorAll('[role="listbox"], [role="menu"]')) {
        if (isVisibleField(popup)) roots.push(popup);
      }
    }
    let ancestor = control?.parentElement;
    while (ancestor && ancestor !== document.body) {
      const classNames = String(ancestor.className || "");
      if (/select|dropdown|picker|combobox/i.test(classNames)) {
        roots.push(ancestor);
        break;
      }
      ancestor = ancestor.parentElement;
    }
    const visiblePopups = [...document.querySelectorAll('[role="listbox"], [role="menu"]')].filter(isVisibleField);
    if (visiblePopups.length === 1) roots.push(visiblePopups[0]);
    // Some custom selects render an unlabelled popup under body instead of
    // keeping options below the control. Admit only visible, positioned
    // popup-like containers with multiple text-only child choices.
    const controlRect = control?.getBoundingClientRect?.();
    if (!controlRect) return [...new Set(roots)];
    const portalCandidates = new Set();
    for (const child of document.body.children) {
      portalCandidates.add(child);
      for (const grandchild of child.children) {
        portalCandidates.add(grandchild);
        for (const popup of grandchild.children) portalCandidates.add(popup);
      }
    }
    for (const y of [controlRect.top - 2, controlRect.bottom + 2, controlRect.top + controlRect.height / 2]) {
      if (y < 0 || y >= window.innerHeight) continue;
      const x = controlRect.left + Math.min(controlRect.width / 2, 120);
      for (let hit of document.elementsFromPoint?.(x, y) || []) {
        while (hit && hit !== document.body) {
          const style = hit.ownerDocument.defaultView?.getComputedStyle?.(hit);
          if (style && ["absolute", "fixed"].includes(style.position)) portalCandidates.add(hit);
          hit = hit.parentElement;
        }
      }
    }
    for (const popup of portalCandidates) {
      if (popup === control || popup.contains(control) || !isVisibleField(popup)) continue;
      const style = popup.ownerDocument.defaultView?.getComputedStyle?.(popup);
      if (!style || !["absolute", "fixed"].includes(style.position)) continue;
      const rect = popup.getBoundingClientRect();
      const horizontalGap = Math.max(0, controlRect.left - rect.right, rect.left - controlRect.right);
      const verticalGap = Math.max(0, controlRect.top - rect.bottom, rect.top - controlRect.bottom);
      if (horizontalGap > 240 || verticalGap > 360) continue;
      if (hasTextChoiceGroup(popup)) roots.push(popup);
    }
    return [...new Set(roots)];
  }

  function hasTextChoiceGroup(root) {
    const parents = [root, ...root.querySelectorAll("*")];
    return parents.some(parent => {
      if (parent.querySelector("input,textarea,select,button,[contenteditable=true]")) return false;
      const children = [...parent.children].filter(child => String(child.innerText || child.textContent || "").trim());
      return children.length >= 2;
    });
  }

  function findCustomOption(value, control = null) {
    const wanted = normalizedOptionText(value);
    if (!wanted) return null;
    const aliases = optionTextAliases(value, control);
    const selector = '[role="option"], [role="menuitem"], [aria-selected="true"], [data-value], li, [class*="option" i], [class*="menu-item" i], [class*="dropdown-item" i], [class*="common-item" i], [class*="menu-content-item" i]';
    const roots = customOptionRoots(control);
    const nodes = roots.flatMap(owner => [...owner.querySelectorAll(selector), ...(owner.matches?.(selector) ? [owner] : [])]);
    // React/Vue select menus are commonly portaled to body. Search those
    // options too, but only when they belong to a nearby popup associated
    // spatially with this control. This avoids picking an identically named
    // option from another closed dropdown elsewhere on the page.
    const controlRect = control?.getBoundingClientRect?.();
    if (controlRect) {
      const portalOptions = [...document.querySelectorAll(selector)].filter(node => {
        if (roots.some(root => root === node || root.contains(node)) || !isVisibleField(node)) return false;
        let ancestor = node.parentElement;
        for (let depth = 0; ancestor && ancestor !== document.body && depth < 6; depth += 1, ancestor = ancestor.parentElement) {
          const rect = ancestor.getBoundingClientRect();
          const style = ancestor.ownerDocument.defaultView?.getComputedStyle?.(ancestor);
          const horizontalGap = Math.max(0, controlRect.left - rect.right, rect.left - controlRect.right);
          const verticalGap = Math.max(0, controlRect.top - rect.bottom, rect.top - controlRect.bottom);
          const popupLike = ancestor.matches?.('[role="listbox"], [role="menu"], [aria-label], [class*="popup" i], [class*="dropdown" i], [class*="menu" i], [class*="picker" i]')
            || (style && ["absolute", "fixed"].includes(style.position) && hasTextChoiceGroup(ancestor));
          if (popupLike && horizontalGap <= 240 && verticalGap <= 360) return true;
        }
        return false;
      });
      nodes.push(...portalOptions);
    }
    const scopedLeaves = roots.flatMap(owner => [...owner.querySelectorAll("*")].filter(node => {
      if (node === control || node.contains(control) || node.querySelector("input,textarea,select,button,[contenteditable=true]")) return false;
      const parent = node.parentElement;
      if (!parent) return false;
      const textSiblings = [...parent.children].filter(sibling =>
        !sibling.querySelector("input,textarea,select,button,[contenteditable=true]")
        && String(sibling.innerText || sibling.textContent || "").trim());
      return textSiblings.length >= 2 && node.children.length === 0 && String(node.textContent || "").trim();
    }));
    const options = [...new Set([...nodes, ...scopedLeaves])].filter(isVisibleField)
      .map(element => ({ element, text: normalizedOptionText(element.innerText || element.textContent), dataValue: normalizedOptionText(element.getAttribute("data-value")) }))
      .filter(item => item.text && (aliases.includes(item.text) || aliases.includes(item.dataValue) || item.text === wanted
        || (Math.min(wanted.length, item.text.length) >= 2 && (item.text.includes(wanted) || wanted.includes(item.text)))));
    const leafOptions = options.filter(item => !options.some(other => other !== item
      && item.element.contains(other.element) && item.text === other.text));
    const exact = leafOptions.filter(item => aliases.includes(item.text) || aliases.includes(item.dataValue) || item.text === wanted);
    if (exact.length) return exact.length === 1 ? exact[0].element : null;
    return leafOptions.length === 1 ? leafOptions[0].element : null;
  }

  const delay = milliseconds => new Promise(resolve => setTimeout(resolve, milliseconds));
  function waitForCustomOption(value, control = null, timeoutMs = 4000, openControl = null) {
    return new Promise(resolve => {
      let finished = false;
      let scheduled = false;
      let scheduleTimer;
      const observer = new MutationObserver(() => {
        if (scheduled) return;
        scheduled = true;
        scheduleTimer = setTimeout(check, 50);
      });
      const finish = option => {
        if (finished) return;
        finished = true;
        clearTimeout(timeout);
        clearTimeout(scheduleTimer);
        observer.disconnect();
        resolve(option);
      };
      const check = () => {
        scheduled = false;
        const option = findCustomOption(value, control);
        if (option) finish(option);
      };
      const timeout = setTimeout(() => finish(null), timeoutMs);
      observer.observe(document.body, { childList: true, subtree: true, attributes: true,
        attributeFilter: ["class", "style", "hidden", "aria-hidden", "aria-expanded"] });
      try { openControl?.(); }
      catch { finish(null); return; }
      check();
    });
  }

  async function selectCustomOption(element, value) {
    const originalValue = String(element.value || "");
    let option = await waitForCustomOption(value, element, 1800, () => element.click());
    if (!option && element.matches?.("input") && !element.readOnly) {
      option = await waitForCustomOption(value, element, 1800, () => setNativeValue(element, value));
    }
    if (!option) {
      if (element.value !== originalValue) setNativeValue(element, originalValue);
      return false;
    }
    option.click();
    const aliases = new Set(optionTextAliases(value, element));
    const selectedValues = () => {
      const widget = element.closest?.('[role="combobox"], [class*="Select-container"], [class*="select-container"]');
      const selectedNodes = widget ? [...widget.querySelectorAll(
        '[aria-selected="true"], [class*="Tag-text"], [class*="display-value"], [class*="singleValue"], [class*="selected-value"], [class*="selection-item"]'
      )].filter(node => node !== element && !node.querySelector("input,textarea,select")) : [];
      return [element.value, ...selectedNodes.map(node => node.innerText || node.textContent || "")]
        .map(normalizedOptionText).filter(Boolean);
    };
    const startedAt = Date.now();
    let stableSince = 0;
    while (Date.now() - startedAt < 900) {
      if (selectedValues().some(selected => aliases.has(selected))) {
        stableSince ||= Date.now();
        if (Date.now() - stableSince >= 100) return true;
      } else stableSince = 0;
      await delay(40);
    }
    if (element.matches?.("input") && normalizedOptionText(element.value) === normalizedOptionText(value)
      && normalizedOptionText(element.value) !== normalizedOptionText(originalValue)) setNativeValue(element, originalValue);
    return false;
  }

  async function waitForAcceptedValue(element, expected, timeoutMs = 500) {
    const expectedTexts = new Set(optionTextAliases(expected, element).map(normalizedProfileValue));
    const read = () => element instanceof HTMLSelectElement
      ? element.selectedOptions?.[0]?.textContent || element.value
      : element.isContentEditable ? element.textContent || "" : element.value || "";
    const deadline = Date.now() + timeoutMs;
    let stableSince = 0;
    do {
      if (expectedTexts.has(normalizedProfileValue(read()))) {
        stableSince ||= Date.now();
        if (Date.now() - stableSince >= 100) return true;
      } else stableSince = 0;
      await delay(30);
    } while (Date.now() < deadline);
    return false;
  }

  async function fillElement(element, value, customWidget) {
    value = dateComponent(element, value);
    if (value === "") return false;
    if (element instanceof HTMLSelectElement) {
      const aliases = optionTextAliases(value, element);
      const options = [...element.options].filter(option => aliases.includes(normalizedOptionText(option.text)));
      if (options.length !== 1) return false;
      setNativeValue(element, options[0].value);
      return waitForAcceptedValue(element, options[0].text);
    }
    if (customWidget) return selectCustomOption(element, value);
    if (element.isContentEditable || element.getAttribute("role") === "textbox") {
      element.textContent = String(value);
      element.dispatchEvent(new InputEvent("input", { bubbles: true, inputType: "insertText", data: String(value) }));
      element.dispatchEvent(new Event("change", { bubbles: true }));
      return waitForAcceptedValue(element, value);
    }
    if (element.matches?.("input, textarea")) {
      setNativeValue(element, value);
      return waitForAcceptedValue(element, value);
    }
    return false;
  }

  chrome.runtime.onMessage.addListener((message, _sender, respond) => {
    resetModuleHeadingCache();
    const fail = error => respond({ ok: false, message: error?.message || "页面表单处理失败，请刷新页面后重试。" });
    if (message?.type === "jatCollectProfileFields") {
      try {
        const mappings = profileMappings(message.profile || {});
        const occurrences = new Map();
        const dateGroups = new WeakMap();
        const isSensitiveControl = item => {
          const type = String(item.element.getAttribute("type") || "text").toLowerCase();
          const label = `${item.label || ""} ${item.element.getAttribute("name") || ""} ${item.element.getAttribute("autocomplete") || ""}`;
          return ["password", "hidden", "file", "button", "submit", "reset", "image"].includes(type)
            || /(?:密码|验证码|校验码|短信码|captcha|verification.?code|sms.?code)/i.test(label);
        };
        const collectionControls = candidates().filter(item => !item.manualOnly
          && (item.customWidget || isTextFillTarget(item.element)) && !isSensitiveControl(item));
        const moduleContexts = buildModuleContexts(collectionControls, message.profile || {});
        const scanCounts = { candidateCount: collectionControls.length, knownCount: 0, unreadableCount: 0, unlabeledCount: 0 };
        const fields = collectionControls
          .map(item => {
            const value = valueForCollection(item.element).trim();
            const fieldContext = moduleContexts.get(item.element);
            const mapping = mappingForCandidate(item, message.profile || {}, mappings, occurrences, dateGroups, null, moduleContexts);
            const ambiguousKnownMapping = fieldContext?.ambiguous && REPEATABLE_PROFILE_MODULES.includes(fieldContext.module)
              && mappings.some(candidate => candidate.section === fieldContext.module
                && candidate.keys.some(key => globalThis.JATProfileTaxonomy?.fieldAliasMatches(item.label, [key])));
            return { item, value, mapping: mapping || (ambiguousKnownMapping ? { section: fieldContext.module } : null), fieldContext };
          });
        let missingCount = 0;
        const collectable = fields.filter(({ item, value, mapping }) => {
            const filledByProfile = jatFilledControls.has(item.element)
              || item.element.getAttribute("data-jat-filled-from-profile") === "true";
            if (!item.label) {
              scanCounts.unlabeledCount += 1;
              return false;
            }
            const eligible = !filledByProfile && !mapping;
            // Value-only matching across the whole profile can hide a new
            // field just because another, unrelated profile field has the
            // same value (for example, two different fields both say 北京).
            if (filledByProfile || mapping) {
              scanCounts.knownCount += 1;
              return false;
            }
            if (!eligible) return false;
            if (isCollectionPlaceholder(value)) {
              missingCount += 1;
              scanCounts.unreadableCount += 1;
              return false;
            }
            return true;
          });
        const fieldsToCollect = collectable.map(({ item, value, fieldContext }) => {
            const sectionContext = sectionContextFor(item.element);
            const section = fieldContext?.fieldModuleOverride ? "基本信息" : sectionContext.section;
            const module = fieldContext?.module || moduleForCandidate(item, section);
            const recordModules = new Set(["education", "experience", "internships", "projects", "campus_experience",
              "language_skills", "awards", "computer_skills", "certificates", "family_members", "publications",
              "patents", "portfolio", "competitions", "skills"]);
            const oneBasedRecordIndex = fieldContext?.recordIndex || recordHint(item.element, module);
            const scope = recordModules.has(module) && oneBasedRecordIndex ? "record" : "module";
            return {
              label: String(item.label || "").trim().slice(0, 160), value: value.slice(0, 5000),
              section: section.slice(0, 100), sectionAmbiguous: Boolean(sectionContext.ambiguous || fieldContext?.ambiguous),
              module, scope, recordIndex: scope === "record" ? Math.max(0, Number(oneBasedRecordIndex) - 1) : 0,
              kind: String(item.kind || "text").slice(0, 40)
            };
          })
          .filter(field => field.label && field.value);
        respond({ ok: true, fields: fieldsToCollect, missingCount, scanCounts, frameHost: location.hostname });
      } catch (error) { fail(error); }
      return false;
    }
    if (message?.type === "jatFillValues") {
      const fill = async () => {
        const target = candidates().find(item => item.element === lastFocusedControl && !item.manualOnly);
        if (!target) {
          respond({ ok: false, filled: 0, skipped: 0, failed: (message.values || []).length,
            message: "请先在网页中点击目标输入框，再点击填写或替换。" });
          return;
        }
        const selected = selectedValueForTarget(message.values, target.label);
        if (!selected) {
          respond({ ok: false, filled: 0, skipped: 0, failed: (message.values || []).length,
            targetLabel: target.label, message: "所选资料中没有唯一匹配当前输入框的字段，请改用单字段填写。" });
          return;
        }
        if (hasMeaningfulCurrentValue(target.element) && !message.overwrite) {
          respond({ ok: true, filled: 0, skipped: 1, failed: 0, targetLabel: target.label,
            message: "当前输入框已有内容；如需覆盖，请点击替换。" });
          return;
        }
        const filled = await fillElement(target.element, selected.value, target.customWidget);
        if (filled) markJatFilled(target.element);
        respond({ ok: filled, filled: filled ? 1 : 0, skipped: 0, failed: filled ? 0 : 1, targetLabel: target.label,
          message: filled ? "" : "当前输入框暂不支持填写该内容。" });
      };
      fill().catch(fail);
      return true;
    }
    if (message?.type !== "jatAutofill" && message?.type !== "jatAutofillV119") return;
    try {
    const profile = message.profile || {};
    if (message.scanOnly) {
      const scan = () => {
        const genericMappings = profileMappings(profile);
        const rawControls = walkRoots().length;
        const contentDocumentControls = document.querySelectorAll("input, textarea, select").length;
        const available = candidates();
        const occurrences = new Map();
        const dateGroups = new WeakMap();
        const matched = available.filter(item => !item.manualOnly && (item.customWidget || isTextFillTarget(item.element)))
          .map(item => ({ ...item, mapping: mappingForCandidate(item, profile, genericMappings, occurrences, dateGroups) }))
          .filter(item => item.mapping && String(item.mapping.value(profile) || "").trim());
        const manual = available.filter(item => item.manualOnly).length;
        const total = available.length;
        return { ok: true, total, rawControls, contentDocumentControls, contentScriptRevision: "0.1.16-direct-query",
          frameHost: location.hostname,
          iframeCount: document.querySelectorAll("iframe, frame").length,
          unmatched: Math.max(0, total - matched.length - manual), matched: matched.length, manual,
          alreadyFilled: matched.filter(item => hasMeaningfulCurrentValue(item.element)).length,
          frame: location.href, fields: available.map(({ label, kind }) => ({ label: label.slice(0, 160), kind })) };
      };
      const result = scan();
      if (result.total) { respond(result); return; }
      waitForCandidates().then(() => respond(scan())).catch(fail);
      return true;
    }
    const fill = async () => {
      const records = await ensureExperienceRecords(profile);
      const genericMappings = profileMappings(profile);
      const available = candidates();
      const occurrences = new Map();
      const dateGroups = new WeakMap();
      const dateWarnings = new WeakMap();
      const eligible = available.filter(item => !item.manualOnly && (item.customWidget || isTextFillTarget(item.element)));
      const moduleContexts = buildModuleContexts(eligible, profile);
      const dateGroupInitialYears = new WeakMap();
      for (const item of eligible) {
        const fieldContext = moduleContexts.get(item.element);
        const group = fieldContext?.dateGroup;
        if (group && !dateGroupInitialYears.has(group)) {
          dateGroupInitialYears.set(group, group.controls.map((control, index) => index % 2 === 0 ? currentValue(control.element) : undefined));
        }
      }
      const localMatched = eligible.map(item => ({ ...item, fieldContext: moduleContexts.get(item.element), mapping: mappingForCandidate(item, profile, genericMappings, occurrences, dateGroups, dateWarnings, moduleContexts) }))
        .filter(item => item.mapping && String(item.mapping.value(profile) || "").trim());
      const locallyUsedPaths = new Set(localMatched.map(item => item.mapping.path));
      const unmatched = eligible.filter(item => !localMatched.some(found => found.element === item.element)
        && !dateWarnings.has(item.element)
        && !moduleContexts.get(item.element)?.ambiguous
        && !(REPEATABLE_PROFILE_MODULES.includes(moduleContexts.get(item.element)?.module)
          && !moduleContexts.get(item.element)?.recordIndex));
      const semantic = await semanticMappings(unmatched, genericMappings, profile, locallyUsedPaths, moduleContexts);
      const aiMatches = semantic.matches;
      const matched = [...localMatched, ...[...aiMatches.entries()].map(([item, mapping]) => ({ ...item,
        fieldContext: moduleContexts.get(item.element), mapping, semantic: true }))];
      let filled = 0;
      let alreadyFilled = 0;
      let skipped = 0;
      let failed = 0;
      const diagnostics = [];
      const matchedByElement = new Map(matched.map(item => [item.element, item]));
      for (const { element, mapping, customWidget } of matched) {
        const value = String(mapping.value(profile) || "").trim();
        if (!value) continue;
        const item = matchedByElement.get(element);
        const existingValue = dateComponentValueForFill(item || { element }, dateGroupInitialYears);
        if (existingValue) {
          alreadyFilled += 1;
          if (!message.overwrite) {
            skipped += 1;
            diagnostics.push({ label: redactMatchText(item.label, profile), kind: item.kind, status: "跳过", reason: "已有内容，未覆盖",
              module: item.fieldContext?.module || item.mapping.section || "other", recordIndex: diagnosticRecordIndex(item.fieldContext) });
            continue;
          }
        }
        if (await fillElement(element, value, customWidget)) {
          markJatFilled(element);
          filled += 1;
          diagnostics.push({ label: redactMatchText(item.label, profile), kind: item.kind, status: "已填写", reason: item.semantic ? "语义匹配" : "本地规则匹配",
            module: item.fieldContext?.module || item.mapping.section || "other", recordIndex: diagnosticRecordIndex(item.fieldContext), recordSource: item.fieldContext?.recordSource || "" });
        } else {
          failed += 1;
          diagnostics.push({ label: redactMatchText(item.label, profile), kind: item.kind, status: "失败", reason: "控件未接受填写",
            module: item.fieldContext?.module || item.mapping.section || "other", recordIndex: diagnosticRecordIndex(item.fieldContext), recordSource: item.fieldContext?.recordSource || "" });
        }
      }
      for (const item of eligible) {
        if (matchedByElement.has(item.element)) continue;
        const context = moduleContexts.get(item.element);
        diagnostics.push({ label: redactMatchText(item.label, profile), kind: item.kind, status: "未匹配",
          reason: dateWarnings.get(item.element) || "没有找到可信的资料匹配",
          module: context?.module || moduleForCandidate(item), recordIndex: diagnosticRecordIndex(context), recordSource: context?.recordSource || "" });
      }
      for (const item of available.filter(candidate => candidate.manualOnly)) {
        diagnostics.push({ label: redactMatchText(item.label, profile), kind: item.kind, status: "需手动处理", reason: "当前控件类型不支持自动填写" });
      }
      respond({ ok: filled > 0 || skipped > 0, filled, alreadyFilled, failed, skipped, recordDiagnostics: records,
        semanticMatched: aiMatches.size, localMatched: localMatched.length, semanticRequested: unmatched.length > 0,
        semanticCandidateCount: semantic.candidateCount, semanticValidCandidateCount: semantic.validCandidateCount,
        semanticWarning: semantic.warning, diagnostics,
        message: filled || skipped ? "" : "未识别到可填写字段；请确认页面表单已展开" });
    };
    fill().catch(fail);
    return true;
    } catch (error) {
      fail(error);
      return false;
    }
  });
  globalThis[scannerInstanceKey] = true;
})();
