# 第五章 HANK · 劳动力流向调整基点 v0.2

2026 年 12 月 11 日封存。Owner 确认 54 档可作为继续优化劳动力流向的可用基点。模型为 2022 年全经济 31 省，两项数据锚为常住人口和 GDP。采用七普迁居存量刻画双边联系，跨省劳动供给对工作地工资的直接弹性为 0.25，河南工作地沿用 1% 示例扣缴。

31 省家户、资产边界和账户已独立回读。权益回报为 4.575635%，全国省外有效劳动占比为 19.883%，各省前三外省去向的 93 个名次中有 88 个与七普一致。有效劳动与实际工时之间的量纲仍待验证。正式科学接受、Results、REAL_GE 均为 False。

[完整结果与 31 省账户](replay/runs/54-bilateral-wage-025-national-mesh4/REPORT.md) · [七普前三名逐省对照](replay/runs/54-bilateral-wage-025-national-mesh4/CENSUS_TOP_THREE.md) · [完整稳态复算命令](replay/runs/54-bilateral-wage-025-national-mesh4/RUN_SPEC.md)

## 恢复与核验

签出此归档分支或提交，进入本目录。model 含本次运行绑定的模型源码。replay 含 54 档结果及 41 档热启动、每档各 31 份模型策略，以及双边矩阵和复算脚本。使用 Python 3.11、NumPy 2.4.6、SciPy 1.17.1、Pillow。以下 PowerShell 命令从已保存策略复核 54 档，不启动新稳态求解。

```powershell
Set-Location replay
$env:PYTHONPATH = (Resolve-Path '../model/src').Path
$env:OPENBLAS_NUM_THREADS = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
python -X utf8 verify_wage_attraction.py runs/54-bilateral-wage-025-national-mesh4 --read-only
```

数值结果、双边劳动与 62 份策略文件按本机原件逐字节保存。公开输入使用可移植路径，54 档已用包内源码重新生成独立回读和边界回执。MANIFEST.sha256 记录包内文件指纹，ORIGINAL_FINGERPRINTS.json 保留本机 54 档的原始指纹以供核对。
