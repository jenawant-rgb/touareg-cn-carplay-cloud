# 12 众行家原厂链路与 OBD / 自建硬件替代评估

状态：2026-12-28 调研。官方资料 + 我们这台途锐的 SleepProbe 实测 + 公开的 MQB e-Golf 社区逆向资料。
**没有做 OBD 实车测试，也没有做任何 CAN 写入**。本文把「已知」「合理推断」「待验」分开写。

## 1. 先说结论

- 途锐的 **Car-Net“Security & Service”（就是远程上锁/解锁、鸣笛、闪灯这一类）走的是 J533
  网关里的独立 eSIM 移动通信模块，不经过 MIB/MH2p 主机的 4G 数据连接**。
  [Touareg SSP 577](https://superetka.com/ssp/pdf/577_ru.pdf) 明确写：
  - Guide & Inform（在线地图、网络电台等）由 **J794 信息电子设备** 的 eSIM 提供；
  - **Security & Service 由 J533 数据总线诊断接口（网关）提供**。J533 在左前排座椅下，
    内部增加了 3G/eSIM 移动通信模块，是“车与 Volkswagen 服务器之间的接口”，诊断地址 `0019`。
  - J533 同时还负责 CAN 网关、FlexRay 主站、诊断主站、12V 蓄电池能量管理、48V 子网
    能量管理和应急呼叫（带自己的应急电源）。
  - SSP 说 J533 带 eSIM 的版本主要在欧洲；其他市场可能给不带 eSIM 的 J533。**中国市场
    具体是哪一版要查这台车的 0019 网关零件号才能确认**；但车主确认众行家的远程功能
    曾经可用，所以车上一定有一套原厂在线通信硬件。
- 原厂锁车后还能远程控车，原因不是“MH2p 主机锁车后还有网”，而是 **J533 这一路仍然
  常电、带自己的 eSIM，并且会在收到服务请求时唤醒相关控制单元**。这解释了我们实测
  09:59:25 锁车后约 85 秒 MH2p 的 ecm0/ecm1 失去 IPv4、100 秒后整机停写——那只是
  被我们改的这台主机，和原厂远程链路无关。
- **只插一个 OBD 设备不能复刻。** 途锐 OBD 口接的是诊断 CAN / 网关；按 MQB 平台
  e-Golf 的公开逆向资料，网关只在点火开关 ON 时才把 OBD 报文转发到其他 CAN，
  点火关掉后 OBD 端做不了远程控车。需要的是：**常电 12V + 自己的 4G + 接到舒适 CAN
  （或等效的车辆控制总线）的 CAN 收发器 + 自己的云和授权**。这是“自建一个替代 OCU”，
  不是“买根 OBD 线”。
- 四条动作里，**闪灯/鸣笛**在 CAN 上属于可逆向的“请求类”信号；**解锁/上锁**牵涉
  门锁/防盗/安全认证，公开的 e-Golf 项目做到 2026 年仍把 door lock/unlock 列在 TODO。
  途锐的 CAN 报文不能假设和 e-Golf (MQB) 一样。
- 只想恢复原厂那套：**续费/恢复众行家服务**仍是最省事、唯一不用动硬件的路径。

## 2. 原厂锁车数据上报

公开的 Car-Net 服务说明里，远程状态页叫 **Doors & Lights**，可看车窗、车门、发动机盖、
后备箱、锁车/解锁状态；状态文字是“**上次数据传输时**的车辆状态”。也就是说手机看到的
是车端已经上报到 VW 服务器的最后状态，不等同于实时轮询（[Security & Service
Service description, Edition 01.2020](https://www.myvolkswagen.net/weconnect/help/sus/security_service_en.pdf)）。

同一份说明书有两处能侧证上报机制：

1. **驻车位置**：“停车并拔钥匙（无钥匙启动则关闭点火）后，车辆用 GPS 坐标计算当前驻车
   位置，并自动保存到服务服务器。” 这是**在事件发生（点火关闭）时上传**，不是持续流。
2. **点火关闭后执行服务会唤醒若干控制单元**，会耗 12V 电；还设有保护：点火关闭时最多
   执行 15 条指令（刷新一次车况也算一条）。这符合“大部分时间睡、按事件/按请求唤醒、
   发完就睡”的原厂设计。

车端状态来源当然是 **舒适 CAN 上的门锁/车门/车窗等控制器**。J533 通过 CAN 读取这些
状态，再用它自己的 eSIM 上到 VW 服务器——不是由信息娱乐主机上报。具体 CAN 报文、
是否每次锁车都立刻上报、服务器对哪些事件感兴趣，公开资料没有写，属于厂商私有实现；
上面是“说明书 + SSP + 常电网关架构”的合理推断。

对照我们的方案：`云·途锐` 用 CloudSense 从 DSI 读 `updateCarLocked`，走 MH2p 的
ecm1 上云；锁车后 MH2p 断电，所以只能看到供电窗口内的最后状态。这条是“我们自选
的只读旁路”，不是原厂链路。

## 3. 原厂远程控车怎么走

官方资料给出的链路可以概括为：

```
手机 App / 网页
   │  登录 VW 账号，VW Ident 实名，锁/解锁还可能要求 S-PIN
   ▼
Volkswagen 服务器
   │  移动网络（J533 内置 eSIM / 3G 或 4G）
   ▼
J533 网关（0019，常电，带自己的应急电源）
   │  车内 CAN / 网关 / 舒适 CAN
   ▼
门锁控制器 / 灯光 / 喇叭等执行器
   │
   └── 状态经原路回报，App 显示“最后一次数据传输”的状态
```

官方说明的边界：

- **Lock & Unlock 必须在车辆静止（不能行驶中）才能执行**，还可能需要 S-PIN；
  使用前要通过 Volkswagen Ident 身份验证。
- **Horn & Turn Signals 只能通过 App，且只能在车辆附近用**（不同国家可能只有闪灯）。
- 车辆关闭点火后为这些服务最多唤醒若干控制单元并发 15 条命令，更多会伤 12V 电瓶。
- eSIM 不可换、控制单元带唯一身份标识，**只有原厂装车单元能被该车服务器接受**；
  单换一台二手 OCU 不行（[Security & Service](https://www.myvolkswagen.net/weconnect/help/sus/security_service_en.pdf)）。
- 官方说“Doors & Lights”只能看、不能改；能改的是单独的“Lock & Unlock”和
  “Horn & Turn Signals”服务。见说明书相应章节。

这就解释了为什么“服务到期”会让 App 功能灰掉：硬件、J533 eSIM 和车辆到服务器的连接
可能都还在，但 **VW 服务器因为合同到期拒绝该 VIN/账号的远程功能**。

## 4. OBD 到底能做到什么

OBD-II 口上常见接线：16 = 蓄电池正、4/5 = 地、6/14 = CAN-H/L。途锐的 16 脚是不是
锁车后仍有 12V **需实车量**；下面能不能控制车辆是另一个更关键的问题。

**只接 OBD 的控制链路大概率断在网关这里：**

- MQB e-Golf 的开源逆向项目 [e-golf-comfort-can](https://github.com/thomasakarlsen/e-golf-comfort-can)
  的 README 写得很直接：“OBD 口并不直接连任何一条 CAN，而是连到网关；网关只在点火
  开关 ON 时才把 OBD 的报文转发到其他 CAN。因此只接 OBD 口不可能实现这些远程控制。”
  他们最终把线接到 **Comfort CAN**，而原车 OCU 也只接在 Comfort CAN 上。
- 同一项目作者在 [OVMS #690](https://github.com/openvehicles/Open-Vehicle-Monitoring-System-3/issues/690#issuecomment-2154563032)
  说：“OBD 口在车没 ON 时基本无用，所以我完全放弃 OBD；原车 OCU 也只接 Comfort CAN。”
  到 2026 年 6 月他们能做到唤醒车辆、闪灯/鸣笛、空调/充电；**门锁/解锁还在待做列表**
  （[后续评论](https://github.com/openvehicles/Open-Vehicle-Monitoring-System-3/issues/690#issuecomment-4626235484)）。
- 途锐（MLB Evo）不是 e-Golf（MQB）。上面是 MQB 的实测结论，途锐需要自己的测量；
  但两者的 OBD 都是接到网关、网关管诊断转发的结构，**不能先假定 OBD 在锁车后可用**。

通用 OBD 的 Mode 01/03/09 是排放/故障码/车辆信息，**没有“上锁/解锁/鸣笛”这种标准
服务**。诊断座能做“输出测试（actuator test）”是另一回事：通常要求点火 ON、用 ODIS/VCDS
这一类专有流程，且新款网关可能还有诊断保护（SFD）；不能把它当成可无人值守的远程控制，
也不适合做成品。

所以 OBD 能做的顶多是：

- 如果 16 脚常电，可给一个自己的 4G 盒子供电（但控制仍走不通）；
- 点火 ON 时读/诊断数据、做一次性的输出测试；
- 某些“OBD 远程控车盒”声称能控车，通常是另接了舒适 CAN / 另埋钥匙 / 走别的通道。
  **不要因为写着 OBD 就以为它能锁车后唤醒并解锁；要问清楚它接哪条总线、如何唤醒。**

## 5. 自建替代 OCU：可以，但要补齐三件事

原厂 J533 其实干的就是“常电 4G + CAN 网关 + 服务器接口”。如果原厂服务用不了，要自建
等价物，最小系统是：

1. **常电 12V → 4G/CPE 与 CAN 节点**。从保险丝盒/端子 30 取电并加保险丝，别直接从
   OBD 一口供电当全部方案。`/dev/ooc`、J533 和网关有原厂的低压保护；自建必须自己
   设计低功耗、定时睡眠、电压门槛，否则会亏电。原厂点火关闭最多 15 条命令的限制
   可以当成安全预算参考。
2. **接对总线**。目标应是 **舒适 CAN（门锁、灯、喇叭等所在）或直接接 J533 的相应
   引脚**；不是只插 OBD 的诊断 CAN。需要该车接线图、找到 J533/OCU 插头。途锐的
   J533 在左前排座椅下（SSP 577）。这一步建议由懂线路的人做，不要碰安全气囊线路。
3. **自己的一套“云 + 授权”**。4G 模块要能持续在线、连我们自己的服务器；手机登录、
   一次性 nonce/短时效、S-PIN 式二次确认、执行后读回锁状态、超时报“未知”、不排队；
   四条动作以外不加白名单。原厂用的是自己的服务器和证书，我们用不了它的后端。

### 各条路线的可行性

| 路线 | 锁车后可用 | 能否遥控门锁/灯/喇叭 | 难度/限制 |
| --- | --- | --- | --- |
| 续费原厂众行家 | 是（原厂设计） | 是，原厂已实现 | 最省事；只是合同/账号问题 |
| MH2p 主机 + 现有云途锐 | 否，约 85 秒后断网、100 秒停写 | 否；本仓库没有这几项写接口 | 这条路已用 SleepProbe 证伪 |
| 只插 OBD 的 4G 盒子 | 不一定（16 脚供电可能还在，但诊断 CAN 网关睡了） | 基本不行 | 诊断 CAN 不去舒适 CAN；无标准 OBD 控车命令 |
| OBD 取电 + 4G + 另接舒适 CAN | 需验证 | 可能：闪灯/鸣笛已见 MQB 社区做到，锁车/解锁仍难 | 要逆向 CAN 唤醒与报文；途锐 MLB 不能照抄 e-Golf |
| 完全替代 OCU（4G + CAN 节点） | 设计上可以 | 同上 | 高难度、需接线、要自担 12V 静态电流与失效安全 |
| 换/借用原厂 J533-OCU | 原厂能 | 原厂能 | eSIM 与 VIN 绑定，二手件不可用；刷软件需授权 |
| 第三方“数字钥匙/远程控车”盒子 | 产品而异 | 要逐项问清楚 | 多数埋钥匙/接 CAN；安全、质保、耗电要自担 |

`闪灯 → 鸣笛 → 解锁/上锁` 的验证顺序仍适用。就我们的目标而言，**现在缺的不是 OBD
读码器，而是一条能到舒适 CAN 的物理接入 + 低功耗 4G 节点**。若只是恢复原厂服务，
续费比这个便宜得多。

## 6. 下一步（需要实车/硬件才能继续）

- 先用 ODIS/VCDS（或维修店）只读确认 `0019` 网关的零件号/是否带 eSIM；这能把
  “SSP 的欧洲版 J533 eSIM 架构”对到中国这台车的零件上。
- 若要自建：需要一只**能收发原始 CAN 帧**的接口（不是只读故障码的普通 ELM327），
  加 12V 常电供电。先**只监听**舒适 CAN：车主按钥匙上锁/解锁/鸣笛/闪灯时抓报文，
  和静止/点火 ON 状态对比；同时确认 OBD 16 脚在锁车后是否仍有 12V。先不要发任何
  门锁/喇叭报文。
- 在确认总线、唤醒帧和报文之前，不买不装“OBD 远程控车盒”，也不写 `/dev/ooc` 或
  J533 的任何配置。

## 参考资料

- [Volkswagen Car-Net Security & Service — Service description, Edition 01.2020](https://www.myvolkswagen.net/weconnect/help/sus/security_service_en.pdf)：
  control unit with eSIM / online connectivity unit、Doors & Lights、Lock & Unlock、
  Horn & Turn Signals、点火关闭时唤醒与 15 条命令限制、停车位置自动上传。
- [Volkswagen Car-Net e-Remote — Service description](https://www.myvolkswagen.net/weconnect/help/eremote/e-remote_en.pdf)：
  eSIM 控制单元、点火关闭时唤醒若干控制单元。
- [Touareg 2019 SSP 577（俄文版）](https://superetka.com/ssp/pdf/577_ru.pdf)：
  J794 eSIM 用于 Guide & Inform；**Security & Service 走 J533（0019）带 eSIM 的网关**；
  J533 在左前排座椅下，兼 12V/48V 能量管理和应急电源。
- [e-Golf Comfort CAN reverse engineering](https://github.com/thomasakarlsen/e-golf-comfort-can)：
  “Why the comfort canbus and not the OBD port?”、OCU 只接 comfort CAN、CAN 唤醒与 BAP。
- [OVMS issue #690](https://github.com/openvehicles/Open-Vehicle-Monitoring-System-3/issues/690#issuecomment-2154563032)：
  MQB e-Golf 社区实测：OBD 在点火关闭时不可用于远程控制；后续做到唤醒、闪灯/鸣笛，
  门锁/解锁仍待做。
- 本仓库 [SleepProbe 实车记录](11-锁车后网络与远程控车.md#7-第一轮实车结果2026-12-27)：
  MH2p 的 ecm0/ecm1 在锁车后约 85 秒失 IPv4、100 秒停写。
