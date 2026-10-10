from jat.executor import IssueSpec


ISSUES = {
    name: IssueSpec(f"sync.{name}", message, suggestion,
                    severity="warning" if name == "SITE_STATUS_WRITE_FAILED" else "error",
                    certainty="unknown" if name in {"FILE_ACCESS_DENIED", "WRITE_FAILED", "SITE_STATUS_WRITE_FAILED"} else "confirmed")
    for name, message, suggestion in [
        ("RECORD_IDENTITY_CONFLICT", "记录 UUID 与绑定身份存在冲突", "检查记录身份与公司绑定"),
        ("FIELD_VALUE_INVALID", "字段值不符合列约束", "查看原值与字段约束"),
        ("WORKBOOK_INVALID", "Excel文件或工作表不可用", "检查文件和工作表"),
        ("FILE_ACCESS_DENIED", "无法保存Excel，文件可能被占用", "关闭文件后重试"),
        ("WRITE_FAILED", "Excel保存失败", "检查文件权限和磁盘空间"),
        ("SITE_STATUS_WRITE_FAILED", "Dashboard已更新，站点状态未刷新", "刷新Dashboard；若仍失败，请检查文件权限"),
        ("DIAGNOSTIC_SAVE_FAILED", "操作详情保存失败", "检查诊断目录访问权限和磁盘空间"),
    ]
}
