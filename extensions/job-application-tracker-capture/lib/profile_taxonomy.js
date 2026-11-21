(() => {
  const normalize = value => String(value || "").normalize("NFKC").toLocaleLowerCase()
    .replace(/[\s\u3000\p{P}\p{S}]/gu, "");

  function editSimilarity(left, right) {
    if (!left || !right) return 0;
    if (left === right) return 1;
    const a = [...left];
    const b = [...right];
    let prior = Array.from({ length: b.length + 1 }, (_, index) => index);
    for (let row = 1; row <= a.length; row += 1) {
      const next = [row];
      for (let column = 1; column <= b.length; column += 1) {
        next[column] = Math.min(next[column - 1] + 1, prior[column] + 1,
          prior[column - 1] + (a[row - 1] === b[column - 1] ? 0 : 1));
      }
      prior = next;
    }
    return 1 - prior[b.length] / Math.max(a.length, b.length);
  }

  function ngramSimilarity(left, right) {
    const grams = value => {
      const chars = [...value];
      if (chars.length <= 2) return new Set(chars);
      const result = new Set();
      for (let index = 0; index < chars.length - 1; index += 1) result.add(chars[index] + chars[index + 1]);
      return result;
    };
    const leftGrams = grams(left);
    const rightGrams = grams(right);
    let overlap = 0;
    for (const gram of leftGrams) if (rightGrams.has(gram)) overlap += 1;
    return leftGrams.size + rightGrams.size ? 2 * overlap / (leftGrams.size + rightGrams.size) : 0;
  }

  function similarity(left, right) {
    const a = normalize(left);
    const b = normalize(right);
    if (!a || !b) return 0;
    if (a === b) return 1;
    const shorter = a.length <= b.length ? a : b;
    const longer = a.length > b.length ? a : b;
    if (shorter.length >= 3 && longer.includes(shorter) && shorter.length / longer.length >= 0.65) return 0.94;
    const edit = editSimilarity(a, b);
    if (Math.min([...a].length, [...b].length) >= 4 && edit >= 0.72) return edit;
    return 0.6 * ngramSimilarity(a, b) + 0.4 * edit;
  }

  const moduleAliases = {
    basic: ["基本信息", "基础信息", "个人信息", "个人资料", "基本资料", "个人基本资料", "个人档案", "候选人信息", "个人概况", "个人详细信息", "personal information", "personal details", "personal profile", "candidate details", "basic information", "basic profile"],
    job_intent: ["求职意向", "应聘意向", "职位意向", "岗位意向", "求职目标", "岗位偏好", "job intent", "career objective"],
    education: ["教育背景", "教育经历", "学历信息", "学习经历", "教育信息", "学历背景", "education", "education background", "academic history"],
    experience: ["工作经历", "工作经验", "任职经历", "职业经历", "工作信息", "职业信息", "work experience", "employment history"],
    internships: ["实习经历", "实习经验", "实习信息", "internship", "internship experience"],
    campus_experience: ["在校经历", "校园经历", "社团经历", "校园实践", "campus experience", "extracurricular experience"],
    projects: ["项目经验", "项目经历", "项目成果", "项目经验", "project experience", "projects"],
    language_skills: ["语言能力", "外语能力", "语言技能", "语言信息", "language skills", "languages"],
    awards: ["获奖经历", "奖励荣誉", "奖项信息", "获奖情况", "awards", "honors"],
    computer_skills: ["计算机技能", "计算机能力", "计算机水平", "computer skills"],
    certificates: ["证书信息", "资格证书", "证书经历", "certificates"],
    family_members: ["家庭成员", "家庭成员信息", "家庭信息", "family members"],
    publications: ["论文发表", "发表论文", "学术论文", "publications"],
    patents: ["专利信息", "专利经历", "patents"],
    portfolio: ["作品集", "作品信息", "作品链接", "portfolio"],
    competitions: ["竞赛经历", "比赛经历", "竞赛信息", "competitions"],
    skills: ["专业技能", "技能信息", "技能特长", "skills"],
    self_evaluation: ["自我评价", "自我描述", "个人简介", "个人介绍", "自我介绍", "self evaluation", "about me"],
  };

  const fieldAliases = {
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
    role: ["职位名称", "岗位名称", "项目角色"], summary: ["项目描述"], expected_salary: ["期望薪资", "期望月薪", "薪资要求"],
    target_role: ["目标职位", "应聘职位", "期望职位"], work_years: ["工作经验", "工作年限"], expected_start_date: ["预计入职时间", "到岗时间"],
    gender: ["性别"], ethnicity: ["民族"], political_status: ["政治面貌"], marital_status: ["婚姻状况"],
    id_type: ["证件类型"], id_number: ["证件号码", "身份证号"], age: ["年龄"], current_address: ["目前住址", "现居住地"],
    salary: ["当前薪资", "当前工资", "薪资"], achievements: ["工作职责", "工作成果", "工作内容", "工作描述", "职责描述", "实习内容", "工作业绩", "业绩"],
    responsibility: ["项目中职责", "本人职责", "职责"], outcomes: ["项目成果"], experience_type: ["经历类型"], work_type: ["经历类型"],
    language: ["语言类型", "外语语种", "语言"], proficiency: ["掌握程度", "熟练程度"], level: ["掌握程度", "熟练程度"],
    listening_speaking: ["听说", "听说能力"], reading_writing: ["读写", "读写能力"],
    self_evaluation: ["自我描述", "自我评价", "自我介绍", "个人简介", "简介"]
  };

  // Used only when the page provides no recognizable section heading. Keep
  // this separate from module-title matching: a field label may suggest a
  // Dashboard module, but it must never override a structural section match.
  const fieldModuleKeys = {
    basic: ["name", "pinyin_name", "former_name", "first_name", "given_name", "last_name", "family_name", "email", "phone",
      "gender", "birth_date", "id_type", "id_number", "city", "website", "age", "height_cm", "weight_kg", "ethnicity",
      "political_status", "marital_status", "health_status", "major_illness_history", "native_place", "native_province",
      "native_city", "native_county", "hukou", "hukou_type", "registered_province", "registered_city", "registered_county",
      "source_place", "exam_province", "exam_city", "family_address", "current_address", "mailing_address", "emergency_name",
      "emergency_relation", "emergency_phone"],
    job_intent: ["preferred_location", "expected_salary", "expected_start_date", "target_role", "employment_type", "relocation", "special_category"],
    education: ["school", "school_name", "college", "major", "degree", "education_level", "start_date", "end_date", "time_range",
      "study_form", "courses", "research_direction", "thesis", "gpa", "major_rank", "advisor", "graduation_month"],
    experience: ["company", "recent_company", "title", "role", "salary", "achievements", "responsibility", "experience_type", "work_type",
      "department", "location", "referee_name", "referee_role", "referee_contact", "leaving_reason", "subordinate_count"],
    internships: ["company", "title", "role", "salary", "achievements", "responsibility"],
    campus_experience: ["experience_type", "role", "responsibility", "achievements"],
    projects: ["name_project", "project", "role", "summary", "description", "bullets", "outcomes", "links", "link", "location"],
    language_skills: ["language", "foreign_language", "proficiency", "level", "certificate", "score", "language_level", "language_score",
      "listening_speaking", "reading_writing"],
    awards: ["award_name", "award_date", "date", "number"],
    self_evaluation: ["self_evaluation"],
    skills: ["special_skills", "skill_type", "details", "category"],
  };

  function resolveFieldModule(label) {
    if (!normalize(label)) return { module: "other", confidence: "none", candidates: [] };
    const scores = new Map();
    for (const [module, keys] of Object.entries(fieldModuleKeys)) {
      for (const key of keys) {
        const aliases = [key.replace(/_/g, " "), ...(fieldAliases[key] || [])];
        const score = Math.max(...aliases.map(alias => similarity(label, alias)));
        scores.set(module, Math.max(scores.get(module) || 0, score));
      }
    }
    const ranked = [...scores.entries()].sort((left, right) => right[1] - left[1]);
    const [bestModule, bestScore] = ranked[0] || [];
    if (!bestModule || bestScore < 0.78) return { module: "other", confidence: "none", candidates: [] };
    const close = ranked.filter(([, score]) => bestScore - score <= 0.04 && score >= 0.78).map(([module]) => module);
    if (close.length > 1) return { module: "other", confidence: "ambiguous", candidates: close };
    return { module: bestModule, confidence: bestScore >= 0.9 ? "high" : "fuzzy", score: bestScore, candidates: [bestModule] };
  }

  function resolveModule(label) {
    if (!normalize(label)) return { module: "other", confidence: "none", candidates: [] };
    const scores = new Map();
    for (const [module, aliases] of Object.entries(moduleAliases)) {
      for (const alias of aliases) {
        const score = similarity(label, alias);
        scores.set(module, Math.max(scores.get(module) || 0, score));
      }
    }
    const ranked = [...scores.entries()].sort((left, right) => right[1] - left[1]);
    const [bestModule, bestScore] = ranked[0] || [];
    if (!bestModule || bestScore < 0.72) return { module: "other", confidence: "none", candidates: [] };
    const close = ranked.filter(([, score]) => bestScore - score <= 0.04 && score >= 0.72).map(([module]) => module);
    if (close.length > 1) return { module: "other", confidence: "ambiguous", candidates: close };
    return { module: bestModule, confidence: bestScore >= 0.88 ? "high" : "fuzzy", score: bestScore, candidates: [bestModule] };
  }

  function fieldAliasMatches(label, aliases) {
    return (aliases || []).some(alias => similarity(label, alias) >= 0.82);
  }

  globalThis.JATProfileTaxonomy = { normalize, similarity, moduleAliases, fieldAliases, resolveModule, resolveFieldModule, fieldAliasMatches };
})();
