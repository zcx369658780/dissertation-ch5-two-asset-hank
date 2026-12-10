# 54 档 · 双边路线与工作地工资弹性 0.25

2022 年 31 省，工作地为行、常住地为列。使用 50 档全国 20% 假设下的双边乘数，省内乘数为 1。相对于 51 档双边劳动式，唯一新增项为 (wⱼ/wᵢ)^0.05，两端使用同轮工作地应发工资。每次家户劳动矩更新后重清 31 个工作地工资，家户 Frisch 逆弹性保持 5。全国省外份额在完整求解中内生变化。41 档是已验家户初值，53 档是冻结家户矩的回放参照。所得情景延续常住人口、GDP 两个锚和河南工作地 1% 示例扣缴。

一次全国求解，权益回报试算区间为 [4.570%, 4.583%]，上限 64 轮全国家户工资反馈，每个回报点上限 30 轮。工作地工资的内部清算不调用家户求解。家户失败、权益回报无括根、超过轮数或验证失败时保留证据。接受阈值沿用原路线，等价工资对数差不超过 5e-8，家户前八项回读误差不超过 1e-7，市场账户最大相对误差不超过 1e-5。科学接受、Results、REAL_GE 均为 False。

## 复算

从少锚定试算目录运行，使用下列新目录。只读输入包括 41 档已验策略、50 档系数和 53 档预演。求解入口检查 53 档选中情景的工资与全部 961 格劳动量，验证入口从保存策略重建消费、分布、劳动矩、工资分配与账户。

```powershell
$env:PYTHONPATH=(Resolve-Path '../model/src').Path
$env:OPENBLAS_NUM_THREADS='1'
$env:MKL_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
python -X utf8 -u solve_wage_attraction.py runs/54-wage-replay --provinces all --rates 0.04570 0.04583 --root --workers 16 --mesh 4 --amax 2500 --bmax 350 --relaxation 1.35 --seed-run runs/41-national-henan-payroll-test-mesh4 --liquid-rate 0.02 --borrowing-spread 0.08 --duration-years 0.5 --chi1 2.25 --payroll-test-worksite 河南 --payroll-test-rate 0.01 --max-feedback-rounds 64
python -X utf8 verify_wage_attraction.py runs/54-wage-replay
python -X utf8 audit_asset_boundaries.py runs/54-wage-replay
python -X utf8 readback_wage_attraction.py runs/54-wage-replay
```

逐省回读包括 Bt、Aht 总量、上半网格资产价值、常住地居民保留／输出及目的地。江苏的工资吸引效应以同一组最终家户矩比较 δ=0 与 0.05 的条件清算。该对照没有单独求解 δ=0 的家户稳态。
