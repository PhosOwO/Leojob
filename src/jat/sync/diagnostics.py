from jat.executor import IssueSpec


ISSUES = {
    name: IssueSpec(f"sync.{name}", message, suggestion, certainty="unknown" if name in {"FILE_ACCESS_DENIED", "WRITE_FAILED"} else "confirmed")
    for name, message, suggestion in [
        ("RECORD_IDENTITY_CONFLICT", "记录 UUID 与绑定身份存在冲突", "检查记录身份与公司绑定"),
        ("FIELD_VALUE_INVALID", "字段值不符合列约束", "查看原值与字段约束"),
        ("WORKBOOK_INVALID", "台账文件或工作表结构不可用", "检查文件、工作表及必要列"),
        ("FILE_ACCESS_DENIED", "台账无法保存，可能被占用或没有访问权限", "关闭占用文件的程序并检查权限"),
        ("WRITE_FAILED", "台账保存失败", "检查文件权限和磁盘空间"),
        ("DIAGNOSTIC_SAVE_FAILED", "操作详情保存失败", "检查诊断目录访问权限和磁盘空间"),
    ]
}
