"""
快乐8预测分析系统 v2.0
运行: streamlit run app.py
"""

import streamlit as st
import analysis_engine as ae
import pandas as pd
import random

st.set_page_config(
    page_title="快乐8预测分析 v2",
    page_icon="🎰",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ============ 样式 ============
st.markdown("""
<style>
.numbers-grid { display: flex; flex-wrap: wrap; gap: 4px; max-width: 600px; }
.num-ball {
    width: 36px; height: 36px; border-radius: 50%;
    display: flex; align-items: center; justify-content: center;
    font-weight: bold; font-size: 13px;
}
.num-ball.odd { background: linear-gradient(135deg, #e74c3c, #c0392b); color: white; }
.num-ball.even { background: linear-gradient(135deg, #3498db, #2980b9); color: white; }
.num-ball.selected { background: linear-gradient(135deg, #9b59b6, #8e44ad); color: white; }
.num-ball.hot { background: linear-gradient(135deg, #e67e22, #d35400); color: white; }
.num-ball.cold { background: linear-gradient(135deg, #7f8c8d, #616a6b); color: white; }
.stat-card { background: #f8f9fa; padding: 15px; border-radius: 10px; border-left: 4px solid #667eea; }
.filter-section { background: #f0f2f6; padding: 15px; border-radius: 8px; margin: 10px 0; }
code { background: #1c1f23; color: #e0e0e0; padding: 2px 6px; border-radius: 4px; font-size: 13px; }
</style>
""", unsafe_allow_html=True)


def render_ball(n: int, cls: str = "", size: int = 36) -> str:
    return f"<div class='num-ball {cls}' style='width:{size}px;height:{size}px;font-size:{size//3}px'>{n:02d}</div>"


def render_numbers(nums: list, cls: str = "") -> str:
    return " ".join(render_ball(n, cls) for n in sorted(nums))


# ============ 侧边栏: 分析配置 ============
st.sidebar.title("⚙️ 分析配置")

# 数据范围
n_periods = st.sidebar.slider("历史数据范围", 20, 500, 100,
    help="基于最近多少期数据分析")

# 名家推荐开关
use_mingjia = st.sidebar.checkbox("📝 使用名家推荐", value=False)
mingjia_days = 30

st.sidebar.markdown("---")

# ============ 过滤约束配置 ============
st.sidebar.subheader("🔍 过滤约束")

with st.sidebar.expander("和值约束", expanded=True):
    sum_constraint_enabled = st.checkbox("启用和值过滤", value=True)
    if sum_constraint_enabled:
        col1, col2 = st.columns(2)
        with col1:
            min_sum = st.number_input("最小和值", 100, 612, 300, 10)
        with col2:
            max_sum = st.number_input("最大和值", 100, 612, 500, 10)

with st.sidebar.expander("奇偶约束", expanded=True):
    odd_constraint_enabled = st.checkbox("启用奇偶过滤", value=True)
    if odd_constraint_enabled:
        col1, col2 = st.columns(2)
        with col1:
            min_odd = st.number_input("最少奇数", 3, 15, 7)
        with col2:
            max_odd = st.number_input("最多奇数", 3, 15, 13)

with st.sidebar.expander("区间约束", expanded=False):
    zone_constraint_enabled = st.checkbox("启用区间过滤", value=False)
    if zone_constraint_enabled:
        zone_min = {}
        zone_max = {}
        for zname in ['01-20', '21-40', '41-60', '61-80']:
            col1, col2 = st.columns(2)
            with col1:
                zone_min[zname] = st.number_input(f"{zname}最少", 0, 8, 0)
            with col2:
                zone_max[zname] = st.number_input(f"{zname}最多", 0, 8, 8)

with st.sidebar.expander("连号约束", expanded=False):
    consecutive_enabled = st.checkbox("启用连号过滤", value=False)
    max_consecutive = st.number_input("最大连号数", 2, 8, 4) if consecutive_enabled else None

with st.sidebar.expander("遗漏约束", expanded=False):
    miss_enabled = st.checkbox("排除超长遗漏号", value=False)
    max_miss_exclude = st.number_input("排除遗漏超过(期)", 5, 30, 10) if miss_enabled else None

with st.sidebar.expander("重号约束", expanded=False):
    repeat_enabled = st.checkbox("启用重号约束", value=False)
    if repeat_enabled:
        col1, col2 = st.columns(2)
        with col1:
            force_repeat_min = st.number_input("最少重号", 0, 10, 3)
        with col2:
            force_repeat_max = st.number_input("最多重号", 0, 10, 7)

st.sidebar.markdown("---")

# 推荐参数
st.sidebar.subheader("🎯 推荐参数")
pick_count = st.sidebar.slider("选号数量", 4, 15, 8)
n_samples = st.sidebar.slider("生成样本数", 10, 200, 50)
n_dan = st.sidebar.slider("胆码数量", 1, min(4, pick_count - 1), 2,
    help=f"胆码个数，拖码自动为 选号数量 - 胆码数量")

# 手动刷新按钮（拉取最新数据 + 重新生成）
if st.sidebar.button("🔄 拉取最新数据并刷新", use_container_width=True):
    try:
        from data_fetcher import fetch_latest
        with st.spinner("正在拉取最新开奖数据..."):
            new_count = fetch_latest()
        st.sidebar.success(f"新增 {new_count} 条，刷新页面...")
    except Exception as e:
        st.sidebar.error(f"拉取失败: {e}")
    st.rerun()

if st.sidebar.button("🎲 重新生成推荐", use_container_width=True):
    st.rerun()

st.sidebar.caption("提示: 拉取数据后再点重新生成")

# 策略映射: 显示名 -> strategy_name
strategy_map = {
    '约束随机': 'constrained_random',
    '重号策略(4+4)': 'repeat',
    '均衡配置': 'balanced',
    '纯随机对照': 'pure_random',
    f'胆拖({n_dan}胆)': 'dan_two',
}

# ============ 主页面 ============
st.title("🎰 快乐8预测分析系统 v2")
st.caption("基于真实数据规律的约束过滤引擎 | ⚠️ 彩票本质是随机游戏，预测仅供参考")

# 加载数据
data = ae.get_data(n_periods)
all_data = ae.get_all_data()
rec = ae.K8Recommender(data, all_data)

# 设置过滤约束
filter_kwargs = {}
if sum_constraint_enabled:
    filter_kwargs['min_sum'] = min_sum
    filter_kwargs['max_sum'] = max_sum
if odd_constraint_enabled:
    filter_kwargs['min_odd'] = min_odd
    filter_kwargs['max_odd'] = max_odd
if zone_constraint_enabled:
    filter_kwargs['min_zone'] = zone_min
    filter_kwargs['max_zone'] = zone_max
if consecutive_enabled:
    filter_kwargs['max_consecutive'] = max_consecutive
if miss_enabled:
    filter_kwargs['max_miss_exclude'] = max_miss_exclude
if repeat_enabled:
    filter_kwargs['force_repeat_min'] = force_repeat_min
    filter_kwargs['force_repeat_max'] = force_repeat_max

rec.set_filter(**filter_kwargs)
analysis = rec.full_analysis()

# ============ 概览 ============
st.subheader("📊 当前数据概览")

col1, col2, col3, col4, col5 = st.columns(5)
with col1:
    st.metric("最新期号", analysis['latest_expect'])
with col2:
    st.metric("数据期数", f"{analysis['total_periods']}期")
with col3:
    st.metric("重号均值", f"{analysis['repeat_mean']:.1f}个/期", help="与上期重号个数")
with col4:
    st.metric("和值", f"{analysis['sum_stats']['mean']:.0f}", help=f"近100期和值\n范围: {analysis['sum_stats']['p10']}-{analysis['sum_stats']['p90']}")
with col5:
    st.metric("奇偶比", f"{analysis['odd_stats']['mean']:.1f}:{10-analysis['odd_stats']['mean']:.1f}")

# 上期开奖
st.markdown(f"**上期开奖** ({analysis['latest_expect']}):")
balls_html = ""
for n in analysis['last_numbers']:
    cls = 'odd' if n % 2 == 1 else 'even'
    balls_html += f"<div class='num-ball {cls}' style='width:36px;height:36px;font-size:12px'>{n:02d}</div>"
st.markdown(f"<div class='numbers-grid'>{balls_html}</div>", unsafe_allow_html=True)

st.divider()

# ============ 真实规律展示 ============
st.subheader("📈 真实统计规律")

col1, col2 = st.columns(2)

with col1:
    st.markdown("**重号数分布** (近200期)")
    repeat_data = analysis['repeat_dist']
    rd_df = pd.DataFrame([
        {'重号数': k, '出现次数': v, '占比': f"{v:.1f}%"}
        for k, v in sorted(repeat_data.items(), key=lambda x: int(x[0]))
    ])
    st.dataframe(rd_df, hide_index=True, use_container_width=True)
    st.caption(f"均值: {analysis['repeat_mean']:.1f}个, 4-6个占比: {analysis['repeat_4to6_pct']:.0f}%")

with col2:
    st.markdown("**和值分布** (近100期)")
    sums_data = analysis['recent_sums']
    if sums_data:
        sum_df = pd.DataFrame({'期号': [f"第{i+1}期" for i in range(len(sums_data))], '和值': sums_data})
        st.bar_chart(pd.Series(sums_data, name='和值').describe())
        st.caption(f"均值: {analysis['sum_stats']['mean']:.0f}, 标准差: {analysis['sum_stats']['std']:.0f}")

st.divider()

# ============ 冷热分布 ============
st.subheader("🔥 冷热分布 (近10期)")

col1, col2, col3 = st.columns(3)
with col1:
    st.markdown(f"**热号** (≥3次): {len(analysis['hot_nums'])}个")
    if analysis['hot_nums']:
        st.markdown(f"<div class='numbers-grid'>{render_numbers(analysis['hot_nums'], 'hot')}</div>", unsafe_allow_html=True)
with col2:
    st.markdown(f"**温号** (1-2次): {len(analysis['warm_nums'])}个")
    st.caption(", ".join(f"{n:02d}" for n in sorted(analysis['warm_nums'])[:20]) + ("..." if len(analysis['warm_nums']) > 20 else ""))
with col3:
    st.markdown(f"**冷号** (0次): {len(analysis['cold_nums'])}个")
    st.caption(", ".join(f"{n:02d}" for n in sorted(analysis['cold_nums'])[:20]) + ("..." if len(analysis['cold_nums']) > 20 else ""))

st.divider()

# ============ 遗漏排行 ============
if analysis['long_missing']:
    st.subheader("⏳ 遗漏排行榜 (Top 15)")
    miss_df = pd.DataFrame(analysis['long_missing'][:15], columns=["号码", "遗漏期数"])
    st.dataframe(miss_df, hide_index=True, use_container_width=True)
    st.caption("⚠️ 注意: 遗漏期数与下期出现率无关（历史数据证明始终~25%）")
    st.divider()

# ============ 预测推荐 ============
next_exp = analysis.get('next_expect', analysis.get('latest_expect', '?'))
st.subheader(f"🎯 预测推荐 (待开奖: {next_exp})")

# 侧边栏: 回测参数
st.sidebar.markdown("---")
st.sidebar.subheader("📊 回测参数")
bt_n_periods = st.sidebar.slider("回测期数", 10, 100, 30,
    help="用最近多少期做历史回测")
bt_n_samples = st.sidebar.slider("回测每期样本数", 10, 100, 30,
    help="每期生成多少注来估算命中")
backtest_enable = st.sidebar.checkbox("启用历史回测", value=True,
    help="每次用历史过去的数据预测当期，对比真实结果")

# 生成各策略结果（不卡界面）
results = {}
rec.set_filter(**filter_kwargs)

# 1. 约束随机
cr_result = rec.strategy_constrained_random(pick_count=pick_count, n_trials=n_samples)
if cr_result.get('error'):
    st.warning(f"约束随机: {cr_result['error']}")
else:
    results['约束随机'] = cr_result

# 2. 重号策略
results['重号策略(4+4)'] = rec.strategy_repeat(pick_count=pick_count, n_trials=n_samples, repeat_ratio=0.5)

# 3. 均衡配置
results['均衡配置'] = rec.strategy_balanced(pick_count=pick_count, n_trials=n_samples)

# 4. 纯随机对照
results['纯随机对照'] = rec.strategy_random(pick_count=pick_count, n_trials=n_samples)

# 5. 胆拖
dan_key = f'胆拖({n_dan}胆)'
results[dan_key] = rec.strategy_dan_two(pick_count=pick_count, n_trials=n_samples, n_dan=n_dan)

# 展示策略对比
if results:
    strategy_tabs = st.tabs(list(results.keys()))

    for tab, (name, result) in zip(strategy_tabs, results.items()):
        with tab:
            col_info, col_samples = st.columns([1, 2])

            with col_info:
                st.markdown(f"**策略**: {name}")
                st.markdown(f"**样本数**: {result.get('total_samples', 0)}")
                st.markdown(f"**和值均值**: {result.get('sum_mean', 0):.0f}")
                st.markdown(f"**奇数均值**: {result.get('odd_mean', 0):.1f}个")
                st.markdown(f"**重号均值**: {result.get('repeat_mean', 0):.1f}个")
                st.markdown(f"**策略说明**: {result.get('strategy_desc', '')}")

                if 'repeat_dist' in result and result['repeat_dist']:
                    st.markdown("**重号分布**:")
                    for k, v in sorted(result['repeat_dist'].items(), key=lambda x: int(x[0])):
                        st.caption(f"  重号{k}个: {v}次")

                # 显示错误信息
                if result.get('error'):
                    st.error(result['error'])

            with col_samples:
                display_count = min(n_samples, 20)
                st.markdown(f"**推荐样本** (前{display_count}注, 共{result.get('total_samples', 0)}注):")
                samples = result.get('samples', [])

                if samples:
                    # 胆拖策略: 分别显示胆码(红)和拖码(白)
                    dan_tuo_list = result.get('sample_dan_tuo', [])

                    for i in range(0, min(display_count, len(samples)), 5):
                        row_samples = samples[i:i+5]
                        row_html = "<div style='display:flex;gap:10px;flex-wrap:wrap;margin:10px 0;'>"
                        for j, nums in enumerate(row_samples):
                            nums_str = " ".join(f"{n:02d}" for n in sorted(nums))

                            if dan_tuo_list and (i + j) < len(dan_tuo_list):
                                dans, tuos = dan_tuo_list[i + j]
                                dan_str = " ".join(f"<span style='color:#ff4b4b;font-weight:bold'>{n:02d}</span>" for n in sorted(dans))
                                tuo_str = " ".join(f"<span style='color:#e0e0e0'>{n:02d}</span>" for n in sorted(tuos))
                                card_body = f"<div style='font-size:13px;line-height:1.8'>{dan_str}&nbsp;<span style='color:#555'>|</span>&nbsp;{tuo_str}</div>"
                                card_sub = "<div style='font-size:10px;color:#888;margin-bottom:2px'>胆码&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;| 拖码</div>"
                            else:
                                card_body = f"<div style='color:#ffffff;font-size:14px;letter-spacing:2px;'>{nums_str}</div>"
                                card_sub = ""

                            row_html += f"<div style='background:#1a1a2e;padding:8px 12px;border-radius:8px;font-family:monospace;border:1px solid #3a3a5c;min-width:180px'>"
                            if card_sub:
                                row_html += f"<div style='font-size:11px;color:#888;margin-bottom:4px'>注{i+j+1}</div>"
                                row_html += card_sub
                            row_html += card_body
                            row_html += "</div>"
                        row_html += "</div>"
                        st.markdown(row_html, unsafe_allow_html=True)
                else:
                    st.warning("无样本")

st.divider()

# ============ 历史回测 ============
st.subheader(f"📊 历史回测 (近{bt_n_periods}期)")

if backtest_enable:
    bt_progress = st.progress(0)
    bt_status = st.empty()
    bt_status.text("正在回测各策略...")

    backtest_results = {}
    strat_names = list(strategy_map.keys())
    for idx, disp_name in enumerate(strat_names):
        bt_status.text(f"回测中: {disp_name} ({idx+1}/{len(strat_names)})")
        bt_progress.progress((idx + 1) / (len(strat_names) * 2))

        strat_key = strategy_map[disp_name]
        backtest_results[disp_name] = rec.backtest_strategy(
            strategy_name=strat_key,
            pick_count=pick_count,
            n_periods=bt_n_periods,
            n_samples=bt_n_samples,
            filter_kwargs=filter_kwargs if disp_name == '约束随机' else {},
            n_dan=n_dan if '胆拖' in disp_name else 2,
        )
        bt_progress.progress((idx + 1.5) / (len(strat_names) * 2))

    bt_progress.empty()
    bt_status.empty()

    # 回测汇总表
    bt_summary_rows = []
    for disp_name, bt_result in backtest_results.items():
        if 'error' in bt_result:
            continue
        s = bt_result['summary']
        bt_summary_rows.append({
            '策略': disp_name,
            '回测期数': s['n_periods'],
            '理论均值': f"{s['theory_hits']:.2f}",
            '实际均值': f"{s['avg_hits']:.2f}",
            'vs理论': f"{s['vs_random']:+.3f}",
            '最好一期命中': s['max_hits_in_period'],
        })

    if bt_summary_rows:
        st.dataframe(pd.DataFrame(bt_summary_rows), hide_index=True, use_container_width=True)

    # 展开回测明细
    with st.expander("📋 回测明细 (每期预测 vs 实际)"):
        bt_detail_tabs = st.tabs(strat_names)
        for disp_name, bt_tab in zip(strat_names, bt_detail_tabs):
            bt_result = backtest_results.get(disp_name, {})
            if 'error' in bt_result or not bt_result.get('detail'):
                bt_tab.info("无回测数据")
                continue
            detail = bt_result['detail']
            # 取前50期明细
            display_detail = []
            for row in detail[:50]:
                display_detail.append({
                    '期号': row['期号'],
                    '预测均值': row['预测均值'],
                    '最高命中': row['最高命中'],
                    '和值': row['和值'],
                    '奇偶': row['奇偶'],
                    '实际号码': " ".join(f"{n:02d}" for n in row['实际号码']),
                })
            bt_tab.dataframe(pd.DataFrame(display_detail), hide_index=True, use_container_width=True)

    st.caption("""
    💡 回测说明: 每次用"更早的N期"数据预测"当期"，统计每期生成样本的平均命中数。
    vs理论为正表示优于纯随机（理论均值=选号数/4），负数表示不如随机。
    差异在±0.2以内可认为无显著差别。
    """)

st.divider()

# ============ 区间热力图 ============
st.subheader("🗺️ 区间出号热力图 (近20期)")

zone_data = ae.zone_heatmap(data, 20)
zone_rows = []
for row in zone_data['rows']:
    r = {'期号': row['expect'], '和值': row['sum'], '奇数': row['odd_count']}
    for z in zone_data['zones']:
        r[z] = str(row[z]) if row[z] else "-"
    zone_rows.append(r)

zdf = pd.DataFrame(zone_rows)
st.dataframe(zdf, hide_index=True, use_container_width=True)

st.divider()

# ============ 名家推荐 ============
if use_mingjia:
    st.subheader("📝 名家推荐分析")
    
    mingjia_data = ae.get_mingjia_data(days=mingjia_days)
    if mingjia_data:
        mingjia_analysis = ae.analyze_mingjia(mingjia_data, all_data)
        
        if mingjia_analysis:
            mj_df = pd.DataFrame([
                {
                    '名家': name,
                    '近10期均命中': f"{info['avg_hits']:.2f}",
                    'vs基准': f"{info['vs_baseline']:+.2f}",
                    '近期趋势': info['trend'],
                    '样本数': info['total_tests'],
                }
                for name, info in sorted(mingjia_analysis.items(), key=lambda x: -x[1]['avg_hits'])
            ])
            st.dataframe(mj_df, hide_index=True, use_container_width=True)
            
            st.caption("""
            📌 名家分析说明: 
            - vs基准为正表示命中高于随机(2.0)水平
            - 趋势: rising(上升)/stable(稳定)/falling(下降)
            - 注意: 名家推荐通常为多注，需按实际选法理解
            """)
        else:
            st.info("名家数据不足，无法分析")
    else:
        st.info(f"近{mingjia_days}天无名家推荐数据")

st.divider()

# ============ 核心结论 ============
with st.expander("🧠 关于预测的核心结论（点击展开）"):
    st.markdown("""
    ## 本系统的分析结论
    
    基于1590期历史数据的深度统计分析，本系统得出以下结论:
    
    ### ❌ 经验误区（已验证无效）
    1. **遗漏回补**: 遗漏1期、5期、10期、20期后，下期出现率始终是 **~25%**。这是随机游戏的本质。
    2. **重号概率**: 历史最高频组合(如27-63)无法预测下期。重号概率高/低的号码实际重号率无差异。
    3. **近期热度**: 追热号策略在过去100期回测中**全面败给纯随机**。
    4. **号码规律**: 特定号码的"走势"、"遗漏K线"等毫无预测意义。
    
    ### ✅ 真实存在的统计规律
    1. **重号数稳定在4-6个**: 占全部期数的68%，这是结构性规律
    2. **和值约808**: 标准差约95，范围通常在677-933
    3. **奇偶比约10:10**: 8个号码中通常7-11个奇数
    4. **区间均匀**: 每区平均出5个，范围2-8个
    5. **Monte Carlo采样在约束下**: 比"预测具体号码"更科学
    
    ### 🎯 本系统的设计思路
    - **不预测号码**（这是不可能的）
    - **用约束过滤极端情况**: 排除和值过小/过大、全奇/全偶等低概率组合
    - **Monte Carlo + 多重过滤**: 生成大量样本，用统计约束过滤
    - **策略对比**: 提供多种策略的推荐组合和回测结果供参考
    
    ### ⚠️ 重要提示
    - 彩票本质是独立随机事件
    - 历史数据无法预测未来
    - 本系统仅供娱乐和数据分析学习
    - 请理性购彩，量力而行
    """)

# ============ 数据更新 ============
with st.expander("📡 数据更新"):
    st.markdown(f"**数据库记录**: {analysis['total_periods']}期 | 从 {data[-1][0]} 到 {data[0][0]}")
    
    col1, col2 = st.columns(2)
    with col1:
        if st.button("🔄 更新最新数据", use_container_width=True):
            try:
                from data_fetcher import fetch_latest
                new_count = fetch_latest()
                st.success(f"新增 {new_count} 条数据")
                st.rerun()
            except Exception as e:
                st.error(f"更新失败: {e}")
    
    with col2:
        if st.button("📥 全量更新 (需较长时间)", use_container_width=True):
            try:
                from data_fetcher import fetch_all
                with st.spinner("更新中..."):
                    count = fetch_all()
                st.success(f"更新完成，共 {count} 期")
                st.rerun()
            except Exception as e:
                st.error(f"更新失败: {e}")
