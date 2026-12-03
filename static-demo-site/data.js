/* All content is synthetic. No company logo, API, or personal data is used. */
window.DEMO_DATA = {
  candidate: {
    name: "林知远", label: "虚构候选人", title: "2027 届 · 软件工程本科", email: "zhiyuan.lin@example.com",
    phone: "000-0000-0000（演示占位）", school: "海岚理工大学（虚构）", gpa: "3.62 / 4.00", rank: "14 / 112",
    graduation: "2027.06", direction: "Java 后端开发 / 云平台研发", cities: "杭州 · 上海 · 深圳",
    summary: "软件工程本科生，具备 Java 服务端开发与基础 AI 应用实践。完成过 Spring Boot、MySQL、Redis 相关实习任务，熟悉接口设计、SQL 调优、缓存和异步任务的基本使用。希望从事后端或云平台研发；对 AI 应用岗位保持关注，并如实呈现当前仍在积累的工程化经验。",
    education: ["数据结构与算法", "操作系统", "计算机网络", "数据库系统", "软件工程", "分布式系统导论"],
    internship: [
      "参与内部工单系统迭代，负责工单查询、状态流转和操作记录等 3 组 REST API；使用 Spring Boot、MySQL、Redis。",
      "排查列表接口慢查询，为高频过滤字段补充联合索引并调整分页查询；在团队 staging 数据集和固定压测脚本下，接口 P95 从约 480ms 降至约 310ms。",
      "为异步通知任务增加幂等键和失败重试记录；在回归样例中重复处理比例从约 1.8% 降至约 0.2%。",
      "为关键状态流转补充参数校验、日志字段和单元测试；与导师一起完成代码评审和灰度验证。"
    ],
    projects: [
      { name: "轻舟校园闲置交易服务", date: "2025.02–2025.06", role: "后端负责人 · 4 人课程项目", bullets: ["基于 Spring Boot、MySQL、Redis 实现商品发布、搜索、收藏、订单和库存预占等 17 个 API。", "针对并发下重复预占库存的问题，使用数据库条件更新和事务约束保护关键状态；通过 60 组并发回归用例验证无超卖。", "补充 API 错误码、分页约束和接口文档；使用 Docker Compose 启动供团队联调。"] },
      { name: "轻舟知识检索助手", date: "2025.09–2025.12", role: "个人项目", bullets: ["使用 Python、FastAPI 和向量检索搭建课程资料问答原型，整理 120 篇公开课程文档并展示引用片段。", "建立 50 条人工整理的验证问题；调整切分长度和 Top-K 后，离线 Hit@5 从 0.68 提升到 0.81。", "记录原型限制：没有生产级权限体系、在线评测和高并发服务能力；回答需回看引用原文。"] }
    ],
    skills: ["Java", "Spring Boot", "MySQL", "Redis", "Python", "FastAPI", "Docker", "Git", "Linux", "JUnit"]
  },
  companies: [
    { id:"co-goose", alias:"鹅厂", inspiration:"腾讯", sector:"社交与内容平台", city:"深圳", jobId:"job-goose-backend", role:"Java 后端开发工程师", fit:"高匹配", status:"简历筛选中", description:"关注高并发服务、平台能力与用户体验的后端岗位样例。", jobSummary:"参与服务端 API 开发、数据库优化和稳定性建设。", favorite:false, applicationId:"app-goose-01" },
    { id:"co-universe", alias:"宇宙厂", inspiration:"字节跳动", sector:"内容与 AI 应用", city:"北京", jobId:"job-universe-ai", role:"AI 应用开发工程师", fit:"有挑战", status:"笔试完成，等待反馈", description:"围绕检索质量、响应链路和结果评估构建 AI 应用的岗位样例。", jobSummary:"参与 RAG 应用、数据处理流程与离线质量评估。", favorite:false, applicationId:"app-universe-01" },
    { id:"co-cat", alias:"猫厂", inspiration:"阿里巴巴", sector:"电商与云计算", city:"杭州", jobId:"job-cat-cloud", role:"云原生后端开发工程师", fit:"高匹配", status:"已收藏，尚未投递", description:"关注云平台服务、开发者工具和线上系统可靠性的岗位样例。", jobSummary:"参与云服务 API、数据存储和基础设施能力建设。", favorite:true, applicationId:null },
    { id:"co-kangaroo", alias:"袋鼠厂", inspiration:"美团", sector:"本地生活与履约", city:"上海", jobId:"job-kangaroo-fulfillment", role:"履约系统后端开发工程师", fit:"高匹配", status:"业务面试邀约", description:"围绕订单履约、状态流转和服务协作设计的业务后端岗位样例。", jobSummary:"参与交易履约链路开发、性能排查和服务治理。", favorite:false, applicationId:"app-kangaroo-01" },
    { id:"co-dog", alias:"狗厂", inspiration:"京东", sector:"零售与供应链", city:"北京", jobId:"job-dog-data", role:"供应链数据开发工程师", fit:"相邻方向", status:"状态待确认", description:"以供应链数据流转和内部平台为背景的工程岗位样例。", jobSummary:"参与数据服务接口、任务状态和数据质量检查。", favorite:false, applicationId:"app-dog-01" },
    { id:"co-bear", alias:"熊厂", inspiration:"百度", sector:"搜索与 AI", city:"北京", jobId:"job-bear-search", role:"搜索应用研发工程师", fit:"有挑战", status:"已收藏，尚未投递", description:"面向搜索应用、查询链路与结果质量的研发岗位样例。", jobSummary:"参与搜索接口、数据接入、基础索引和质量验证。", favorite:true, applicationId:null },
    { id:"co-pig", alias:"猪厂", inspiration:"网易", sector:"游戏与内容", city:"杭州", jobId:"job-pig-server", role:"游戏服务端开发工程师", fit:"相邻方向", status:"暂不考虑", description:"以在线游戏服务和实时状态管理为背景的服务端岗位样例。", jobSummary:"参与服务端功能、状态同步和稳定性改进。", favorite:false, applicationId:null },
    { id:"co-rice", alias:"米厂", inspiration:"小米", sector:"智能设备与 IoT", city:"北京", jobId:"job-rice-iot", role:"IoT 平台后端工程师", fit:"高匹配", status:"在线测评待完成", description:"围绕设备接入、平台 API 和数据服务的后端岗位样例。", jobSummary:"参与设备平台服务、数据处理和接口测试。", favorite:false, applicationId:"app-rice-01" },
    { id:"co-flower", alias:"花厂", inspiration:"华为", sector:"ICT 与云服务", city:"深圳", jobId:"job-flower-cloud", role:"云服务研发工程师", fit:"有挑战", status:"流程结束，未通过", description:"关注云服务研发、工程质量和平台可靠性的岗位样例。", jobSummary:"参与云服务模块开发、测试和问题定位。", favorite:false, applicationId:"app-flower-01" },
    { id:"co-puzzle", alias:"拼厂", inspiration:"拼多多", sector:"电商与数据平台", city:"上海", jobId:"job-puzzle-data", role:"数据平台后端开发工程师", fit:"高匹配", status:"已查看，待决定", description:"以数据平台服务、任务调度和查询 API 为背景的岗位样例。", jobSummary:"参与数据服务接口、任务状态管理与性能优化。", favorite:false, applicationId:null }
  ],
  jds: [
    { id:"jd-goose-01", jobId:"job-goose-backend", company:"鹅厂", title:"Java 后端开发工程师", intro:"参与平台服务端模块的设计、开发和维护，围绕稳定性、可观测性和用户请求效率持续改进服务质量。此为虚构岗位样例。", responsibilities:["参与 Java 服务端 API 的开发、联调和维护。","配合完成 MySQL 数据表设计、SQL 排查和基础性能优化。","为缓存、异步任务和状态流转编写测试，协助排查服务问题。","参与代码评审、文档维护和版本发布流程。"], requirements:["计算机相关专业本科及以上，熟悉 Java 基础、集合、异常和面向对象设计。","了解 Spring Boot、HTTP/API、MySQL 和常用数据结构。","有项目或实习经历，能说明设计取舍、测试方式和个人负责范围。","了解 Redis、消息队列、Linux 或容器工具者优先。"], match:"Java/Spring Boot、MySQL、Redis 和 API 项目经历直接相关；可补充说明索引调整前后的测试口径及幂等方案边界。", level:"高匹配" },
    { id:"jd-universe-02", jobId:"job-universe-ai", company:"宇宙厂", title:"AI 应用开发工程师", intro:"参与面向用户或内部团队的 AI 应用原型开发，关注检索质量、响应链路和结果评估。此为虚构岗位样例。", responsibilities:["使用 Python 或 Java 构建 AI 应用服务接口和数据处理流程。","参与 RAG 功能开发，整理数据、验证召回并展示引用来源。","建立离线评测样例，定位检索和回答质量问题。","与产品、算法和后端团队协作，逐步完善稳定性、监控和权限边界。"], requirements:["计算机相关专业，具备扎实编程、数据结构和 API 开发基础。","了解向量检索、RAG、提示词和模型调用的基本流程。","能用可复现样例解释质量改进，不把原型结果等同于生产效果。","有评测、服务部署、并发或数据治理经验者优先。"], match:"有 120 篇课程资料和 50 条离线问题集的 RAG 原型；缺少生产部署、权限管理和在线评测经验，应如实呈现为能力差距。", level:"有挑战" },
    { id:"jd-bear-03", jobId:"job-bear-search", company:"熊厂", title:"搜索应用研发工程师", intro:"参与搜索应用服务端功能开发，关注数据接入、查询接口和结果质量。此为虚构岗位样例。", responsibilities:["开发搜索相关服务接口，配合数据和算法团队完成结果接入。","维护查询链路、基础索引配置和日志指标。","通过测试样例定位召回、排序或接口性能问题。","参与服务可用性改进和技术文档维护。"], requirements:["计算机相关专业本科及以上，熟悉 Java/C++/Python 中至少一门。","具备数据结构、算法、数据库和计算机网络基础。","能分析接口性能与数据质量问题，具备良好的测试习惯。","有搜索引擎、倒排索引、分布式系统或信息检索项目经验者优先。"], match:"后端 API 和数据库基础可迁移；目前没有倒排索引或搜索排序项目证据，建议明确写成待补足方向。", level:"有挑战" }
  ],
  applications: [
    { id:"app-goose-01", companyId:"co-goose", date:"2026-10-13", status:"简历筛选中", statusType:"active", updated:"2026-11-24", timeline:[{date:"10-13",title:"已投递",detail:"建立本地跟踪记录。"},{date:"10-22",title:"简历筛选中",detail:"样例状态更新。"},{date:"11-24",title:"最近检查",detail:"状态未变化。"}] },
    { id:"app-universe-01", companyId:"co-universe", date:"2026-10-16", status:"笔试完成，等待反馈", statusType:"active", updated:"2026-11-26", timeline:[{date:"10-16",title:"已投递",detail:"建立本地跟踪记录。"},{date:"11-10",title:"收到笔试",detail:"样例流程进入笔试阶段。"},{date:"11-25",title:"完成笔试",detail:"候选人标记已完成。"},{date:"11-26",title:"捕获确认状态",detail:"识别到笔试已完成，等待反馈。"}] },
    { id:"app-kangaroo-01", companyId:"co-kangaroo", date:"2026-10-19", status:"业务面试邀约", statusType:"active", updated:"2026-11-27", timeline:[{date:"10-19",title:"已投递",detail:"建立本地跟踪记录。"},{date:"11-12",title:"完成线上测评",detail:"样例流程进入评估阶段。"},{date:"11-27",title:"捕获到面试邀约",detail:"状态更新为业务面试邀约。"}] },
    { id:"app-dog-01", companyId:"co-dog", date:"2026-10-21", status:"状态待确认", statusType:"review", updated:"2026-11-28", timeline:[{date:"10-21",title:"已投递",detail:"建立本地跟踪记录。"},{date:"11-28",title:"捕获结果待确认",detail:"公司匹配，但页面未显示完整岗位名称；未自动覆盖当前状态。",pending:true}] },
    { id:"app-rice-01", companyId:"co-rice", date:"2026-10-18", status:"在线测评待完成", statusType:"wait", updated:"2026-11-24", timeline:[{date:"10-18",title:"已投递",detail:"建立本地跟踪记录。"},{date:"11-24",title:"收到在线测评",detail:"待候选人完成。",pending:true}] },
    { id:"app-flower-01", companyId:"co-flower", date:"2026-10-14", status:"流程结束，未通过", statusType:"closed", updated:"2026-11-20", timeline:[{date:"10-14",title:"已投递",detail:"建立本地跟踪记录。"},{date:"11-20",title:"流程结束",detail:"样例结果：未通过。"}] }
  ],
  captures: [
    { id:"cap-cat-first", companyId:"co-cat", applicationId:"app-cat-demo-01", kind:"new", date:"2026-11-29", pageCompany:"猫厂", pageRole:"云原生后端开发工程师", pageStatus:"简历筛选中", pageUpdated:"2026-11-29", beforeStatus:"尚未建立投递记录", afterStatus:"简历筛选中", result:"捕获成功：已在虚构工作台中新建猫厂投递记录。", explanation:"公司、岗位与刚才从岗位机会进入的页面一致。", newApplication:{date:"2026-11-29",status:"简历筛选中",statusType:"active",updated:"2026-11-29"} },
    { id:"cap-universe-01", companyId:"co-universe", applicationId:"app-universe-01", kind:"success", date:"2026-11-26", pageCompany:"宇宙厂", pageRole:"AI 应用开发工程师", pageStatus:"笔试已完成", pageUpdated:"2026-11-26", beforeStatus:"笔试待完成", afterStatus:"笔试完成，等待反馈", result:"匹配到唯一投递记录，状态更新为“笔试完成，等待反馈”。", explanation:"公司、岗位和投递时间均吻合。" },
    { id:"cap-kangaroo-01", companyId:"co-kangaroo", applicationId:"app-kangaroo-01", kind:"success", date:"2026-11-27", pageCompany:"袋鼠厂", pageRole:"履约系统后端开发工程师", pageStatus:"业务面试邀约", pageUpdated:"2026-11-27", beforeStatus:"线上测评中", afterStatus:"业务面试邀约", result:"匹配到唯一投递记录，状态更新为“业务面试邀约”。", explanation:"公司和岗位字段吻合。此回放不会创建真实日历事件。" },
    { id:"cap-dog-01", companyId:"co-dog", applicationId:"app-dog-01", kind:"review", date:"2026-11-28", pageCompany:"狗厂", pageRole:"平台方向实习", pageStatus:"测评完成", pageUpdated:"2026-11-28", beforeStatus:"简历筛选中", afterStatus:"状态待确认", result:"检测到投递记录，但岗位信息不足以确认关联；等待人工核对。", explanation:"只识别到公司和模糊岗位方向，因此保留原状态。" }
  ],
  advice: [
    { id:"adv-goose-01", jdId:"jd-goose-01", title:"把性能优化写清楚", evidence:"实习经历：联合索引调整；固定压测下 P95 约 480ms → 310ms。", suggestion:"在简历中同时说明 staging 环境、基线和个人负责动作；面试时准备解释压测规模与局限。", rewrite:"负责工单查询接口性能排查，为高频过滤条件补充联合索引并调整分页查询；在团队 staging 数据和固定压测脚本下，接口 P95 从约 480ms 降至约 310ms。", action:"建议只调整表述，不新增经历或数据。" },
    { id:"adv-universe-01", jdId:"jd-universe-02", title:"呈现原型证据，也说明工程化差距", evidence:"轻舟知识检索助手：120 篇资料、50 条离线问题集、Hit@5 0.68 → 0.81。", suggestion:"补充引用展示和评测集构造方式；把生产部署、权限管理、在线评测明确列为待积累能力。", rewrite:"搭建课程资料 RAG 原型，整理 120 篇公开资料并构建 50 条人工评测问题；调整切分和 Top-K 后离线 Hit@5 从 0.68 提升至 0.81。该项目未实现生产部署、权限体系和在线评测。", action:"不把个人原型描述成生产系统。" },
    { id:"adv-bear-01", jdId:"jd-bear-03", title:"突出可迁移能力，不虚构搜索经历", evidence:"已有 API、数据库、测试和查询性能排查经历；没有倒排索引或排序项目证据。", suggestion:"强调后端接口、数据处理与质量验证能力；搜索索引和排序经验作为明确差距。", rewrite:"具备 Java 服务端 API 开发、MySQL 查询优化和回归测试经验，可迁移至搜索应用服务的接口维护与数据质量验证；目前尚无倒排索引或排序系统项目经验。", action:"展示岗位匹配说明，不生成虚构项目。" }
  ],
  assistantAnswers: {
    progress:"目前有 6 条样例投递：宇宙厂笔试完成待反馈，袋鼠厂有业务面试邀约，狗厂捕获结果待确认，米厂测评待完成；鹅厂在简历筛选中，花厂流程已结束。以上均为虚构演示数据。",
    dog:"狗厂捕获页识别到公司和“平台方向实习”，但没有完整岗位名称。为了避免把状态写到错误记录，样例工作台保留原记录并等待确认。",
    universe:"候选人有一个课程资料 RAG 原型和离线评测记录，能对应岗位的检索与评估要求；生产部署、权限体系和在线评测经验仍是差距。回答只依据样例简历和样例 JD。",
    capture:"正式产品由浏览器扩展在支持网站的个人投递记录页读取进度，并交给本机工作台处理。这个静态页面只回放预置样例，不会访问网站。",
    confirm:"已在当前浏览器的演示副本中更新标记。没有请求服务器，也没有改动真实投递记录。"
  }
};
