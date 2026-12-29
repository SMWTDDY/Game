# 夜场街机 · Arcade Lab

在 Windows 空闲时寻找能离线运行的开源小游戏。每款游戏先跑同一组操作，再用其他策略挑战最难的一批。系统只录游戏画布，自动剪出失误和纪录时刻。

仓库仅包含框架、控制器、测试和文档。游戏、运行时引擎、成绩、视频与本机配置均在安装后生成，默认留在本机。运行不需要模型密钥或 GitHub 令牌。

## 本地启动

需要 Windows 10 或 11、Python 3.11+、Node.js 20+、Microsoft Edge 和带 libx264 的 FFmpeg。确认 python、node 和 ffmpeg 在 PATH，Python 目录含 pythonw.exe。以下命令从仓库目录用 PowerShell 执行。

```powershell
python -m pip install -r requirements.txt
npm install
python -X utf8 league.py setup
python -X utf8 -m unittest discover -s tests
python -X utf8 league.py once
python -X utf8 league.py status
```

setup 取回固定版本的 crisp-game-lib 与 lodash.clonedeep，校验 SHA-256。首次运行 once 时如果你还在操作电脑，会生成等待页。需要先看发现结果时，可以在未启用计划任务前单独执行以下命令。

```powershell
python -X utf8 discover.py --data data --initial --limit 12
```

## 启用或停止后台任务

```powershell
.\install.ps1
Get-ScheduledTaskInfo -TaskName ArcadeLab-Idle
python -X utf8 league.py pause
python -X utf8 league.py resume
```

安装脚本为当前登录用户注册一个普通权限的可见任务 ArcadeLab-Idle。约一分钟后首次检查，此后每 5 分钟一次。任务不要求保存密码，不唤醒电脑，不在电池供电时开局。移动仓库前请先移除任务。移除任务会保留本地记录和成片。

```powershell
Unregister-ScheduledTask -TaskName ArcadeLab-Idle
```

默认打开 `outputs/小游戏后台.html` 看最新战绩，刷新页面读取新数据。无声 MP4 在 `outputs/游戏集锦/`。如有需要，可以在安装时传入 `-Data` 与 `-Output`，调用 league.py 时使用对应的 `--data` 与 `--output`。为保护隐私，请让运行数据留在版本控制范围之外。

## 实际如何运行

1. **发现游戏**　从 [ABA Games 1.0](https://github.com/abagames/crisp-game-lib-games)、[1.1](https://github.com/abagames/crisp-game-lib-11-games)、[1.2](https://github.com/abagames/crisp-game-lib-12-games) 和 GitHub 公开仓库搜索中持续找新作品。通常每 6 小时扫描一次，遇到满批或部分失败时约 1 小时后继续。每轮最多新增 12 款，按标识和文件摘要排重，遵守请求预算和退避时间。筛选目标为标准 MIT 许可、单脚本、兼容现有引擎且无需外部资源的游戏。不是任意网页游戏的通用播放器。
2. **安静运行**　键鼠空闲 180 秒，系统负载、可用内存和磁盘满足条件后才启动。全屏或演示状态会推迟开局。调度进程降至空闲优先级，最多使用两个逻辑处理器。一次只运行一个游戏，默认每轮最多 4 个批次。守护进程约每 0.3 秒检查输入，发现活动就终止自己的工作进程。已写入的成绩保留，未完成局重新排队。
3. **挑战策略**　每款先用三种固定输入各玩最多 15 秒。已玩至少三局且未通关、未触及时间上限的游戏中，历史最长存活越短，越优先接受新策略挑战。极短异常局移出难度榜。每五个批次中保留一轮重新试玩旧游戏。时长只代表当前策略下的难度，不同游戏的分值互不比较。
4. **控制器**　通用策略包括节奏按压、拖动、像素追踪和避障。部分游戏使用专用视觉策略。控制器只根据画面、时间和上次动作决策，不修改分数或游戏规则。加入适配时，在 agents/ 中编写控制器，在 player.cjs 注册，并更新 league.py 的策略选择。
5. **录像与剪辑**　每两帧记录一张游戏画面，按 60 Hz 游戏时钟剪成 30 fps、720×1280、H.264 无音轨视频。挑选首个越过纪录的时刻、险些追平、快速出局或最后一秒得分等事件，保留慢放和结局。达到时限单独标记。每款每类一般间隔 6 小时，显著突破可以提前入选。滚动 24 小时最多 8 条，集锦目录接近 2 GiB 时暂停新剪辑。旧片不会自动删除。
6. **恢复**　SQLite 保存逐局成绩与轮换位置。剪片中断保留原始帧，待空闲重试。个别不兼容游戏失败后延迟重试。查看 data/worker.log、data/last-error.log 和本地状态页了解运行情况。

## 执行边界

发现器仅访问 GitHub API 和原始文件域名，保存源码出处及许可信息。它会检查脚本结构、资源与音频引用。外部 JavaScript 仅在启用 Chromium 沙箱的独立无头浏览器上下文内运行，禁止外部网络请求、下载、弹窗和音频，未接入桌面截图或系统输入。静态筛选和沙箱不能保证陌生代码完全可信，应保持 Edge 更新，使用普通用户权限。不要把下载的游戏脚本交给 Node 执行。

项目只生成本地回放，没有自动发布到平台的功能。再分发时请单独核对各游戏来源与许可。电脑休眠、关机、注销或持续忙碌期间不会推进对局。
