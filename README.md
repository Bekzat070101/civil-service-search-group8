# 职向｜公务员招录检索与政策问答

按学历、专业和地区查找公务员职位，打开官方原文核对报考条件。随项目附带 **3,148 个职位、4,614 组资格和 487 个公文片段**。

## 在 Windows 上打开网站

1. **装好软件。** 安装 [Python 3.13](https://www.python.org/downloads/windows/)（保留 Python Launcher）和 [MySQL Installer 8.0](https://dev.mysql.com/downloads/installer/)。在 MySQL 安装器里选 **Custom**，勾选 **MySQL Server 8.0** 和 **MySQL Workbench 8.0**。已安装可跳过。
2. **下载源码。** 在 [GitHub 项目首页](https://github.com/Bekzat070101/civil-service-search-group8) 点绿色 **Code → Download ZIP**。右键压缩包选「全部解压」，打开解压后能看到 `README.md` 的文件夹。
3. **双击 `启动测试.cmd`。** 首次运行需联网安装依赖，脚本会自动建库、导入数据并打开 [职向](http://127.0.0.1:8058/)。使用时保留黑色窗口，结束后回到窗口按回车。下次直接双击即可。

**试一次查岗**　关键词填 `200110011001`，专业填「法律」，学历选「本科」，点「查找职位」应为 0 条。只把学历改成「硕士」再查，应出现 1 条。

## 在 MySQL Workbench 看表

保持网站运行。打开 Workbench，点 **MySQL Connections** 旁的 **＋**，新建一个连接。

| 设置项 | 填写内容 |
| --- | --- |
| Connection Name | 职向测试库 |
| Connection Method | Standard (TCP/IP) |
| Hostname / Port | `127.0.0.1` / **`43337`** |
| Username / Password | `root` / 留空 |

点 **Test Connection → OK**，双击新连接。在左侧 **Schemas** 展开 **公务员报考_第8组_开发 → Tables**，可以看到 **13 张表**。右键「职位」选 **Select Rows** 查看数据。没看到库时，先刷新 Schemas，再确认端口是 `43337`。

> 空密码仅用于本机独立测试库。不要修改原来 3306 实例的密码，也不要把测试库开放到公网。

**更多功能**　查岗和公文关键词检索开箱可用。登录需创建账号，语义检索和 AI 问答需另配本地服务。详见[运行指南](docs/运行指南.md)。
