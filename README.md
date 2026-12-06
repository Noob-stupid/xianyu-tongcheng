# 望都同城求助（fish-msget）

从闲鱼（goofish.com）把**保定同城**的代办 / 求助类帖子捞出来，按区县和分类排好、存本地，
点一下直接跳闲鱼 App 对应商品页。桌面端与 Android APK 同一套代码（APK 单机离线运行，不依赖电脑）。

> 一个「本地生活服务的信息聚合工具」：帮跑腿、宠物喂养、接送孩子、汽车保养这类个体服务者，
> 不用一直刷手机，也能第一时间看到同城谁在找人办事。

## 功能

- 按关键词检索闲鱼 PC 搜索接口（mtop + `_m_h5_tk` 签名，纯 Python 标准库实现，零第三方依赖）
- **用闲鱼自带的「地区筛选」抓全保定**，并区分到区县（莲池 / 竞秀 / 望都 / 涿州…），望都县永远排最前
- 自动分类：宠物喂养 / 接送孩子 / 汽车保养 / 汽车检测 / 跑腿代办 / 家政维修，带命中理由和相关度
- **区分「客户求助」和「同行接单」**，默认只看客户求助；引流 / 钓鱼帖自动折叠隐藏
- **人工一票纠错**：点「这是同行 / 这是客户求助 / 不相关」，记住卖家和标题模板，以后同类自动归类
- **筛私信**：客户发帖后收到的擦边、传单、招聘、贷款消息粘进来，按「该不该理」排序（真客户 / 待人工看 / 有风险 / 垃圾）
- 存进 SQLite，按分类 / 区县 / 时间段 / 收藏 / 关键词筛，增量去重（`item_id` 主键）
- 手机优先的网页界面（同一套 UI 直接塞进 APK 的 WebView）
- **App 内可视化登录**：直接在 APK 里打开闲鱼登录页，登录完点一下自动存 Cookie
- 一键跳转：网页版、App 直达 `fleamarket://item?id=xxx`、Android `intent://…package=com.taobao.idlefish`
- 导出 CSV；抓取进度实时可见
- 新帖系统通知：抓到最近 30 分钟内的非引流帖会弹通知，点通知直接回到那条帖子

## 免责声明

- 本项目**仅供学习与个人自用**。请遵守闲鱼 / 淘宝的用户协议与 robots 规则，**不要用于批量采集、商业转售或二次分发数据**。
- 抓取频率请自行克制（默认 3 分钟一轮已接近安全线），过于频繁会触发平台风控并可能导致账号受限，**风险自负**。
- 项目不含任何账号、Cookie、数据文件；Cookie 只保存在你本机 / 本机 App 私有目录，不会被上传到任何服务器。
- 作者不对使用本项目产生的任何后果负责。

## 快速开始（桌面）

需要 Python 3.9+（无第三方依赖）。

```bat
run.bat
:: 等价于 python app/desktop/run.py  ->  http://127.0.0.1:8787
```

第一次用要先登录：

```bat
登录并导入Cookie.bat
```

它会打开一个受控浏览器，你正常登录闲鱼，脚本检测到「真实搜索请求成功」后自动把 Cookie 存到 `data/cookie.txt`。

## 打包 APK

需要 JDK 17、Android SDK（platform 34 + build-tools）、Gradle 8.9+（项目没有带 wrapper，用系统 Gradle 即可）。

```bat
set JAVA_HOME=C:\Program Files\Java\jdk-17
set ANDROID_HOME=D:\Android SDK
gradle -p android assembleDebug
:: 产物：android/app/build/outputs/apk/debug/app-debug.apk
```

APK 里 Python 由 [Chaquopy](https://chaquo.com/chaquopy/) 提供（Python 3.11），界面是 WebView 加载 `app/server/static`，
数据操作通过 `FishNative` JS 桥调用同一个 `app/core`。

## 目录结构

```
app/core/        纯标准库核心：mtop 签名与请求、解析、判定、分类、存储、业务服务、路由
app/server/      桌面端 HTTP 服务 + 前端（static/）
app/desktop/     桌面入口 run.py
android/         Android 壳（WebView + Chaquopy + 前台服务 + 登录页）
scripts/         抓 Cookie、跑一次、重判、自检等辅助脚本
tests/           单元测试（python -m unittest discover -s tests -t .）
docs/            设计与技术方案
```

## 设计要点（踩过的坑）

### 1. 同城筛选不要靠关键词

闲鱼 PC 搜索接口支持地区筛选，但参数藏得深：

```json
"extraFilterValue": "{\"divisionList\":[{\"province\":\"河北\",\"city\":\"保定\",\"area\":\"\"}],\"excludeMultiPlacesSellers\":\"0\",\"extraDivision\":\"\"}"
```

配合 `fromFilter=true` 才是真·同城。只用关键词搜「望都」，你会得到全国一堆无关结果。
行政区 ID 可以通过 `mtop.taobao.idle.division.all.get` 拿到（河北 130000 / 保定 130600 / 望都县 130631）。

### 2. 列表接口没有发布时间

列表返回的 `exContent.area` 只有省，精确城市要靠详情接口 `mtop.taobao.idle.awesome.detail`
（`sellerDO.publishCity`、`itemDO.GMT_CREATE_DATE_KEY`）。详情接口有频率限制，所以只对「地区不明」的条目做补全。

### 3. 求助者 vs 接单者，规则能做的很有限

实测保定全城的服务类帖子，**绝大多数是同行在招揽生意**，真正的「找人办事」帖很少（个体服务者通常直接搜服务、私聊下单，不发帖）。
所以本项目的策略不是硬分类，而是：

- 语式规则给个**初始判定**（第一人称求帮忙 vs 自我介绍接单）
- 卖家维度**连坐**：同一卖家被人工标一次，他的其它帖子一起改判
- 标题模板维度要**两次确认**才自动生效，避免一次误点污染
- 结果只影响排序和默认视图，绝不隐藏真实数据

### 4. 登录态

Cookie 里的 `_m_h5_tk` 是 mtop 签名的 token 来源；没有时会先拿到 `FAIL_SYS_TOKEN_EMPTY` 并在响应头下发新的，
客户端吸收后重试即可。APK 里的可视化登录用 WebView + `CookieManager`，把 UA 里的 `; wv` 去掉以避开 WebView 特征识别，
并用 `unb=` / `tracknick=` 判断「真的登录了」（游客态也会下发 `cookie2`）。

## 测试

```bash
python -m unittest discover -s tests -t .
```

## License

[MIT](LICENSE)
