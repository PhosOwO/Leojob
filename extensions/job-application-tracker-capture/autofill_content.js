(() => {
  const scannerInstanceKey = "__jatAutofillInstalled_0_1_19";
  if (globalThis[scannerInstanceKey]) return;
  let lastFocusedControl = null;
  const FILLABLE_TARGET_SELECTOR = 'input:not([type="radio"]):not([type="checkbox"]):not([type="file"]), textarea, select, [contenteditable="true"], [role="textbox"], [role="combobox"], [role="listbox"]';

  function rememberFocusedControl(event) {
    const path = event.composedPath?.() || [event.target];
    const target = path.find(node => node instanceof Element && node.matches?.(FILLABLE_TARGET_SELECTOR));
    if (target && !target.disabled && target.getAttribute("aria-disabled") !== "true") {
      lastFocusedControl = target;
      chrome.runtime.sendMessage({ type: "jatManualTargetFocused" }).catch(() => {});
    }
  }

  document.addEventListener("focusin", rememberFocusedControl, true);
  document.addEventListener("pointerdown", rememberFocusedControl, true);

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
      .map(id => root.getElementById?.(id)?.innerText || root.querySelector?.(`#${CSS.escape(id)}`)?.textContent || "");
    const bits = [element.labels ? [...element.labels].map(label => label.innerText).join(" ") : "",
      ...labelledBy, element.getAttribute("aria-label"), element.getAttribute("placeholder"),
      element.getAttribute("name"), element.getAttribute("autocomplete"), element.getAttribute("title"),
      element.id ? root.querySelector?.(`label[for="${CSS.escape(element.id)}"]`)?.innerText : ""];
    const parent = element.closest("label");
    if (parent) bits.push(parent.innerText);
    const group = element.closest("fieldset, [role=group], [role=radiogroup]");
    if (group) bits.push(group.querySelector("legend")?.innerText || group.getAttribute("aria-label") || "");
    const section = element.closest('section, [role="region"], [class*="apply-block"]');
    const sectionTitle = (section?.innerText || "").split(/\n/).map(text => text.trim()).find(Boolean);
    if (sectionTitle) bits.push(sectionTitle);
    const previousText = element.previousElementSibling?.innerText || element.previousElementSibling?.textContent || "";
    if (previousText.trim()) bits.push(previousText.trim().slice(0, 100));
    const container = element.closest("[data-field]") || element.closest(".form-item")
      || element.closest('[class*="form-group"]') || element.closest('[class*="field"]') || element.parentElement;
    const controls = container?.querySelectorAll?.('input, textarea, select, [contenteditable="true"], [role="textbox"], [role="combobox"]') || [];
    if (container && container !== document.body && container !== document.documentElement && controls.length <= 2) {
      bits.push((container.innerText || container.textContent || "").slice(0, 160));
    }
    return [...new Set(bits.filter(Boolean).map(text => String(text).replace(/\s+/g, " ").trim())
      .filter(text => !/^(?:nope|new[-_]password)$/i.test(text)))].join(" ").toLocaleLowerCase();
  }

  function sectionFor(element) {
    let container = element.parentElement;
    while (container && container !== document.body) {
      if (container.matches?.('section, [role="region"], [class*="apply-block"], fieldset')) {
        const heading = container.querySelector("h1, h2, h3, h4, h5, h6, legend, [role=heading], [class*=blockTitle], [class*=block-title]");
        const text = heading?.innerText || heading?.textContent || container.getAttribute("aria-label") || "";
        if (String(text).trim()) return String(text).replace(/\s+/g, " ").trim().slice(0, 100);
      }
      container = container.parentElement;
    }
    return "";
  }

  const synonyms = {
    name: ["姓名", "名字", "真实姓名", "候选人姓名"], email: ["邮箱", "电子邮件", "联系邮箱"], phone: ["手机", "手机号", "联系电话", "电话号码"],
    birth_date: ["出生日期", "出生年月", "生日"], city: ["目前所在城市", "当前所在城市", "现居城市", "当前所在地"],
    native_place: ["籍贯"], native_province: ["籍贯省"], native_city: ["籍贯市"], native_county: ["籍贯区县"],
    preferred_location: ["期待工作地点", "期望工作地点", "期望城市", "意向工作地点"],
    school: ["学校名称", "学校", "院校", "毕业院校", "就读学校"], college: ["学院", "院系"], major: ["专业名称", "所学专业", "专业"],
    degree: ["学位"], education_level: ["学历", "最高学历"], start_date: ["开始时间", "入学时间", "开始日期"],
    end_date: ["结束时间", "毕业时间", "结束日期"], time_range: ["就读时间", "教育时间", "起止时间"],
    study_form: ["学习形式"], courses: ["专业课程"], research_direction: ["研究方向"], thesis: ["毕业论文"],
    gpa: ["gpa", "平均绩点"], major_rank: ["专业排名"], advisor: ["导师"], graduation_month: ["毕业时间"],
    company: ["公司", "公司名称", "最近公司", "工作单位", "雇主", "任职公司"], title: ["职位", "岗位", "职务", "职位名称"],
    role: ["职位名称", "岗位名称", "项目角色"],
    summary: ["项目描述"],
    expected_salary: ["期望薪资", "期望月薪", "薪资要求"],
    target_role: ["目标职位", "应聘职位", "期望职位"], work_years: ["工作经验", "工作年限"], expected_start_date: ["预计入职时间", "到岗时间"],
    gender: ["性别"], ethnicity: ["民族"], political_status: ["政治面貌"], marital_status: ["婚姻状况"],
    id_type: ["证件类型"], id_number: ["证件号码", "身份证号"],
    current_address: ["目前住址", "现居住地"], native_province: ["籍贯省"], native_city: ["籍贯市"],
    salary: ["当前薪资", "当前工资", "薪资"], achievements: ["工作职责", "工作成果", "工作内容", "工作描述", "职责描述", "实习内容", "工作业绩", "业绩"], responsibility: ["项目中职责", "本人职责", "职责"],
    outcomes: ["项目成果"], experience_type: ["经历类型"], work_type: ["经历类型"],
    language: ["语言类型", "外语语种", "语言"], proficiency: ["掌握程度", "熟练程度"], level: ["掌握程度", "熟练程度"],
    listening_speaking: ["听说", "听说能力"], reading_writing: ["读写", "读写能力"],
    self_evaluation: ["自我描述", "自我评价", "自我介绍", "个人简介", "简介"]
  };

  const MODULE_LABELS = {
    basic: "基础信息", job_intent: "求职意向", education: "教育经历", experience: "工作经历",
    internships: "实习经历", campus_experience: "在校经历", projects: "项目经验", language_skills: "语言能力", awards: "获奖经历",
    self_evaluation: "自我描述", application_extra: "补充资料", skills: "技能"
  };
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
    const normalized = String(label || "");
    return /教育背景|教育经历/.test(normalized) ? "education"
      : /实习经历/.test(normalized) ? "internships"
        : /工作经历/.test(normalized) ? "experience"
          : /项目经验|项目经历/.test(normalized) ? "projects"
            : /语言能力/.test(normalized) ? "language_skills"
              : /获奖经历/.test(normalized) ? "awards"
                : /求职意向/.test(normalized) ? "job_intent"
                  : /自我描述/.test(normalized) ? "self_evaluation"
                    : /基础信息|基本信息|个人信息/.test(normalized) ? "basic" : "other";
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
    if (module === "internships" || module === "campus_experience" || module === "experience") return rows;
    return module === "education" || module === "projects" ? rows : [];
  }

  function addRecordButton(section, module) {
    const words = module === "internships" ? /添加.*(实习|经历)|新增.*(实习|经历)|添加一条|新增一条/i
      : module === "campus_experience" ? /添加.*(在校|经历)|新增.*(在校|经历)|添加一条|新增一条/i
        : module === "experience" ? /添加.*(工作|经历)|新增.*(工作|经历)|添加一条|新增一条/i
        : module === "projects" ? /添加.*(项目|经历)|新增.*(项目|经历)|添加一条|新增一条/i
          : /添加.*(教育|经历)|新增.*(教育|经历)|添加一条|新增一条/i;
    const buttons = [...section.querySelectorAll("button,[role=button]")].filter(button => isVisibleField(button) && words.test(String(button.innerText || button.getAttribute("aria-label") || "").trim()));
    return buttons.length === 1 ? buttons[0] : null;
  }

  async function ensureExperienceRecords(profile, requestedModule) {
    const report = [];
    const modules = ["experience", "internships", "campus_experience", "projects", "education"];
    for (const module of modules) {
      const rows = experienceRows(profile, module);
      if (!rows.length) continue;
      const headings = [...document.querySelectorAll("h1,h2,h3,h4,[role=heading],legend")]
        .filter(node => moduleFromLabel(String(node.innerText || "")) === module);
      const sections = headings.map(heading => {
        let node = heading;
        while (node.parentElement && node.parentElement !== document.body
          && node.parentElement.querySelectorAll("input,textarea,select").length < 80
          && ![...node.parentElement.querySelectorAll("h1,h2,h3,h4,[role=heading],legend")].some(other => other !== heading && moduleFromLabel(other.innerText) !== module)) node = node.parentElement;
        return node;
      });
      const unique = [...new Set(sections)].filter((node, index) => !sections.slice(0, index).some(parent => parent.contains(node)));
      if (unique.length !== 1) { report.push(`${MODULE_LABELS[module]}：模块边界不明确，未自动新增`); continue; }
      const root = unique[0];
      let blocks = [...root.querySelectorAll("[data-record-index],[data-row-index]")];
      if (!blocks.length) {
        const cards = [...root.querySelectorAll("fieldset,[class*=record],[class*=Record],[class*=item],[class*=Item]")]
          .filter(node => node.querySelectorAll("input,textarea,select").length > 0);
        blocks = cards.length ? cards : [root];
      }
      let count = blocks.length;
      while (count < rows.length) {
        const button = addRecordButton(root, module);
        if (!button) { report.push(`${MODULE_LABELS[module]}：未找到唯一的模块内新增按钮，停止新增`); break; }
        button.click();
        await delay(350);
        blocks = [...root.querySelectorAll("[data-record-index],[data-row-index]")];
        if (!blocks.length) {
          const cards = [...root.querySelectorAll("fieldset,[class*=record],[class*=Record],[class*=item],[class*=Item]")]
            .filter(node => node.querySelectorAll("input,textarea,select").length > 0);
          blocks = cards.length ? cards : [root];
        }
        if (blocks.length <= count) { report.push(`${MODULE_LABELS[module]}：点击后未确认新记录，停止新增`); break; }
        count = blocks.length;
      }
      if (count >= rows.length) report.push(`${MODULE_LABELS[module]}：已确认 ${count} 条记录`);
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
      const keys = [key.replace(/_/g, " "), ...(synonyms[key] || [])];
      if (["name", "pinyinname", "formername", "firstname", "givenname", "lastname", "familyname", "email", "phone", "birthdate", "website",
        "school", "degree", "major", "educationlevel", "startdate", "enddate", "timerange", "studyform", "courses",
        "researchdirection", "thesis", "gpa", "majorrank", "advisor", "graduationmonth", "company", "title", "role", "summary",
        "project", "bullets", "links", "link", "description", "date", "nameproject",
        "gender", "ethnicity", "politicalstatus", "maritalstatus", "idtype", "idnumber", "nativeplace", "nativeprovince",
        "nativecity", "nativecounty", "registeredprovince", "registeredcity", "registeredcounty", "hukoutype", "currentaddress",
        "city", "preferredlocation", "targetrole", "workyears", "expectedstartdate", "expectedsalary", "relocation", "specialcategory",
        "salary", "achievements", "responsibility", "outcomes", "experiencetype", "worktype", "language", "proficiency", "level",
        "certificate", "score", "awarddate", "foreignlanguage", "languagelevel", "languagescore",
        "listeningspeaking", "readingwriting", "selfevaluation"].includes(normalizedKey)) {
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
    if (!module || module === "other") return true;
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

  async function semanticMappings(unmatched, mappings, profile, excludedPaths = new Set()) {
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
      const section = redactMatchText(sectionFor(item.element), profile);
      const context = `${section} ${item.label}`.trim();
      return {
        id: `f${index}`,
        label: redactMatchText(item.label, profile),
        module: moduleFromLabel(context),
        section,
        control: item.datePicker ? "date" : item.customWidget ? "custom-select" : item.kind,
        record: recordHint(item.element)
      };
    });
    try {
      const result = await chrome.runtime.sendMessage({ type: "jatSemanticFieldMatch", fields: fieldRows, candidates: candidateRows });
      if (!result?.ok || !Array.isArray(result.matches)) return { matches: new Map(), warning: result?.message || "AI 匹配暂不可用，已保留本地匹配结果。", candidateCount: 0, validCandidateCount: 0 };
      const fieldById = new Map(unmatched.map((item, index) => [`f${index}`, { item, field: fieldRows[index] }]));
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
          const fieldRecord = field.record;
          const profileRecord = /:(\d+)$/.exec(descriptor.record || "")?.[1];
          if (fieldRecord && profileRecord && Number(fieldRecord) !== Number(profileRecord)) continue;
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

  function recordHint(element) {
    const row = element?.closest?.("[data-record-index], [data-row-index]");
    const value = row?.getAttribute("data-record-index") || row?.getAttribute("data-row-index") || "";
    return /^\d{1,2}$/.test(value) ? String(Number(value) + 1) : "";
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

  function matchMapping(label, profile, mappings, occurrences = new Map(), moduleHint = "") {
    const normalized = label.replace(/[：:()（）]/g, " ").replace(/\s+/g, " ").trim();
    if (/期待线下面试城市/.test(normalized) || /期待工作地点.{0,8}排序/.test(normalized)) return null;
    // Never infer a relative's personal details from the candidate's own profile.
    if (/父亲|母亲|父母|配偶|子女|兄弟姐妹|亲属|家属|受雇于本公司/.test(normalized)) return null;
    if (/专业\s*(属于|类别)/.test(normalized)) return null;
    const certificateField = /证书|资格证/.test(normalized);
    const highestSchoolField = /最高学历/.test(normalized) && /院校|学校/.test(normalized);
    const highestMajorField = /最高学历/.test(normalized) && /专业/.test(normalized);
    const detectedModule = moduleHint || moduleFromLabel(normalized);
    const sectionPath = detectedModule === "other" ? "" : detectedModule;
    const direct = fields.filter(mapping => {
      if (certificateField && !mapping.keys.some(key => /证书名称|资格证/.test(key))) return false;
      if (highestSchoolField && !mapping.keys.some(key => /最高学历.*(院校|学校)/.test(key))) return false;
      if (highestMajorField && !mapping.keys.some(key => /最高学历.*专业/.test(key))) return false;
      // “专业属于/专业类别” is a classification question, not the candidate's major.
      if (mapping.keys.includes("专业") && /专业\s*(属于|类别)/.test(normalized)) return false;
      if (sectionPath && mapping.sections && !mapping.sections.includes(sectionPath)) return false;
      return mapping.keys.some(key => normalized.includes(key.toLocaleLowerCase())) && String(mapping.value(profile) || "").trim();
    });
    if (/\b(first|given|last|family|sur)\s+name\b/.test(normalized)) {
      return direct.find(mapping => mapping.keys.some(key => /first name|given name|last name|family name|surname/.test(key))) || null;
    }
    if (direct.length) return direct.sort((a, b) => Math.max(...b.keys.map(key => key.length)) - Math.max(...a.keys.map(key => key.length)))[0];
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
    const group = `${families[0]}:${candidates[0].key}`;
    const occurrence = occurrences.get(group) || 0;
    occurrences.set(group, occurrence + 1);
    const selected = uniqueMappings[Math.min(occurrence, uniqueMappings.length - 1)];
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

  function dateComponent(element, value) {
    const placeholder = String(element?.getAttribute?.("placeholder") || "").trim();
    if (placeholder !== "年" && placeholder !== "月") return value;
    const text = String(value || "").trim();
    const yearMatch = /(?:^|\D)((?:19|20)\d{2})(?=\D|$)/.exec(text);
    if (!yearMatch) return "";
    if (placeholder === "年") return `${yearMatch[1]}年`;
    const remainder = text.slice(yearMatch.index + yearMatch[0].length);
    const monthMatch = /(?:^|\D)(1[0-2]|0?[1-9])(?=\D|$)/.exec(remainder);
    return monthMatch ? `${Number(monthMatch[1])}月` : "";
  }

  function mappingForCandidate(item, profile, mappings, occurrences, dateGroups) {
    const dateGroup = item.element.closest?.('[class*="month-range-select"]');
    if (dateGroup && dateGroups.has(dateGroup)) return dateGroups.get(dateGroup);
    const mapping = matchMapping(item.label, profile, mappings, occurrences,
      moduleFromLabel(`${sectionFor(item.element)} ${item.label}`));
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
    const selectedText = selected ? [...selected.querySelectorAll('[class*="Tag-text"], [class*="display-value"]')]
      .map(item => item.innerText || item.textContent || "").filter(Boolean).join(" ") : "";
    return [element.value, element.isContentEditable ? element.textContent : "", selectedText].filter(Boolean).join(" ").trim();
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

  function findCustomOption(value) {
    const wanted = normalizedOptionText(value);
    if (!wanted) return null;
    const options = [...document.querySelectorAll('[role="option"], [role="menuitem"], li, [class*="option" i], [class*="menu-item" i], [class*="dropdown-item" i], [class*="common-item" i], [class*="menu-content-item" i]')]
      .filter(isVisibleField)
      .map(element => ({ element, text: normalizedOptionText(element.innerText || element.textContent) }))
      .filter(item => item.text && (item.text === wanted || (Math.min(wanted.length, item.text.length) >= 2
        && (item.text.includes(wanted) || wanted.includes(item.text)))));
    const exact = options.filter(item => item.text === wanted);
    const pool = exact.length ? exact : options;
    const unique = [...new Map(pool.map(item => [item.text, item])).values()];
    return unique.length === 1 ? unique[0].element : null;
  }

  const delay = milliseconds => new Promise(resolve => setTimeout(resolve, milliseconds));
  async function waitForCustomOption(value, timeoutMs = 4000) {
    const deadline = Date.now() + timeoutMs;
    while (Date.now() < deadline) {
      const option = findCustomOption(value);
      if (option) return option;
      await delay(150);
    }
    return null;
  }

  async function selectCustomOption(element, value) {
    element.click();
    await delay(180);
    let option = findCustomOption(value);
    if (!option && element.matches?.("input") && !element.readOnly) {
      setNativeValue(element, value);
      option = await waitForCustomOption(value);
    }
    if (!option) return false;
    option.click();
    await delay(120);
    return true;
  }

  async function fillElement(element, value, customWidget) {
    value = dateComponent(element, value);
    if (value === "") return false;
    if (element instanceof HTMLSelectElement) {
      const wanted = normalizedOptionText(value);
      const options = [...element.options].filter(option => normalizedOptionText(option.text).includes(wanted));
      if (options.length !== 1) return false;
      setNativeValue(element, options[0].value);
      return true;
    }
    if (customWidget) return selectCustomOption(element, value);
    if (element.isContentEditable || element.getAttribute("role") === "textbox") {
      element.textContent = String(value);
      element.dispatchEvent(new InputEvent("input", { bubbles: true, inputType: "insertText", data: String(value) }));
      element.dispatchEvent(new Event("change", { bubbles: true }));
      return true;
    }
    if (element.matches?.("input, textarea")) {
      setNativeValue(element, value);
      return true;
    }
    return false;
  }

  chrome.runtime.onMessage.addListener((message, _sender, respond) => {
    const fail = error => respond({ ok: false, message: error?.message || "页面表单处理失败，请刷新页面后重试。" });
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
            message: "所选资料中没有唯一匹配当前输入框的字段，请改用单字段填写。" });
          return;
        }
        if (currentValue(target.element) && !message.overwrite) {
          respond({ ok: true, filled: 0, skipped: 1, failed: 0, message: "当前输入框已有内容；如需覆盖，请点击替换。" });
          return;
        }
        const filled = await fillElement(target.element, selected.value, target.customWidget);
        respond({ ok: filled, filled: filled ? 1 : 0, skipped: 0, failed: filled ? 0 : 1,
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
          alreadyFilled: matched.filter(item => currentValue(item.element)).length,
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
      const eligible = available.filter(item => !item.manualOnly && (item.customWidget || isTextFillTarget(item.element)));
      const localMatched = eligible.map(item => ({ ...item, mapping: mappingForCandidate(item, profile, genericMappings, occurrences, dateGroups) }))
        .filter(item => item.mapping && String(item.mapping.value(profile) || "").trim());
      const locallyUsedPaths = new Set(localMatched.map(item => item.mapping.path));
      const unmatched = eligible.filter(item => !localMatched.some(found => found.element === item.element));
      const semantic = await semanticMappings(unmatched, genericMappings, profile, locallyUsedPaths);
      const aiMatches = semantic.matches;
      const matched = [...localMatched, ...[...aiMatches.entries()].map(([item, mapping]) => ({ ...item, mapping, semantic: true }))];
      let filled = 0;
      let alreadyFilled = 0;
      let skipped = 0;
      let failed = 0;
      const diagnostics = [];
      const matchedByElement = new Map(matched.map(item => [item.element, item]));
      for (const { element, mapping, customWidget } of matched) {
        const value = String(mapping.value(profile) || "").trim();
        if (!value) continue;
        if (currentValue(element)) {
          alreadyFilled += 1;
          if (!message.overwrite) {
            skipped += 1;
            const item = matchedByElement.get(element);
            diagnostics.push({ label: redactMatchText(item.label, profile), kind: item.kind, status: "跳过", reason: "已有内容，未覆盖" });
            continue;
          }
        }
        if (await fillElement(element, value, customWidget)) {
          filled += 1;
          const item = matchedByElement.get(element);
          diagnostics.push({ label: redactMatchText(item.label, profile), kind: item.kind, status: "已填写", reason: item.semantic ? "语义匹配" : "本地规则匹配" });
        } else {
          failed += 1;
          const item = matchedByElement.get(element);
          diagnostics.push({ label: redactMatchText(item.label, profile), kind: item.kind, status: "失败", reason: "控件未接受填写" });
        }
      }
      for (const item of eligible) {
        if (matchedByElement.has(item.element)) continue;
        diagnostics.push({ label: redactMatchText(item.label, profile), kind: item.kind, status: "未匹配", reason: "没有找到可信的资料匹配" });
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
