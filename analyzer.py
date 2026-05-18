"""
快乐8数据分析引擎
热度矩阵 / 遗漏追踪 / 名家战绩分析 / 预测推荐
"""
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timedelta
import math

DB_PATH = "data/k8.db"

# 数字范围
MIN_NUM = 1
MAX_NUM = 80


class K8Analyzer:
    def __init__(self, limit=100):
        self.limit = limit
        self.data = self._load_data()
        self.all_numbers = [str(i).zfill(2) for i in range(1, 81)]

    def _load_data(self):
        """加载本地数据"""
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute('''
            SELECT expect, date, numbers FROM kaijiang
            ORDER BY expect DESC LIMIT ?
        ''', (self.limit,))
        rows = c.fetchall()
        conn.close()
        return [{'expect': r[0], 'date': r[1], 'numbers': r[2].split(',')} for r in rows]

    # ========== 基础统计 ==========

    def get_frequency(self):
        """各数字出现频率（最近N期）"""
        all_nums = []
        for d in self.data:
            all_nums.extend(d['numbers'])
        freq = Counter(all_nums)
        # 补齐没有出现的数字
        result = {}
        for n in self.all_numbers:
            result[n] = freq.get(n, 0)
        return result

    def get_missing(self):
        """各数字遗漏期数（当前距离上次出现过了多少期）"""
        last_appear = {}
        for i, d in enumerate(self.data):
            for num in d['numbers']:
                if num not in last_appear:
                    last_appear[num] = i

        result = {}
        for n in self.all_numbers:
            if n in last_appear:
                result[n] = last_appear[n]  # 遗漏期数 = 当前索引
            else:
                result[n] = len(self.data)  # N期都没出现
        return result

    def get_theory_freq(self):
        """理论频率（每期20个号码，80选20）"""
        return 20 / 80  # = 0.25

    def get_hot_threshold(self, percentile=70):
        """热号阈值（频率高于某百分位）"""
        freq = self.get_frequency()
        values = sorted(freq.values(), reverse=True)
        idx = int(len(values) * (1 - percentile / 100))
        return values[max(0, idx - 1)]

    def get_cold_threshold(self, percentile=30):
        """冷号阈值"""
        freq = self.get_frequency()
        values = sorted(freq.values())
        idx = int(len(values) * (percentile / 100))
        return values[min(idx, len(values) - 1)]

    # ========== 热度矩阵 ==========

    def get_heat_matrix(self, window=10):
        """热度矩阵：每个数字在最近N期窗口内的热度"""
        windows_data = self.data[:window]
        result = {}
        for n in self.all_numbers:
            count = 0
            for d in windows_data:
                if n in d['numbers']:
                    count += 1
            result[n] = count
        return result

    def get_trend(self, window=30):
        """趋势：最近N期 vs 前N期 的频率对比"""
        recent = self.data[:window] if len(self.data) >= window else self.data
        older = self.data[window:window*2] if len(self.data) >= window*2 else self.data[window:]

        recent_freq = Counter()
        for d in recent:
            recent_freq.update(d['numbers'])

        older_freq = Counter()
        for d in older:
            older_freq.update(d['numbers'])

        result = {}
        for n in self.all_numbers:
            r = recent_freq.get(n, 0) / max(len(recent), 1)
            o = older_freq.get(n, 0) / max(len(older), 1)
            result[n] = {
                'recent': round(r, 3),
                'older': round(o, 3),
                'trend': 'up' if r > o * 1.2 else ('down' if r < o * 0.8 else 'stable'),
                'diff': round(r - o, 3)
            }
        return result

    # ========== 遗漏分析 ==========

    def get_miss_distribution(self):
        """遗漏分布统计"""
        miss = self.get_missing()
        dist = Counter(miss.values())
        return dict(sorted(dist.items()))

    def get_long_missing(self, threshold=5):
        """长期未出现的数字（可配置过滤阈值）"""
        miss = self.get_missing()
        return [n for n, v in miss.items() if v >= threshold]

    # ========== 预测推荐核心算法 ==========

    def recommend(self,
                  exclude_long_missing=True,
                  long_missing_threshold=5,
                  hot_weight=0.4,
                  trend_weight=0.3,
                  balance_weight=0.3,
                  prefer_hot=True,
                  min_hot_count=3,
                  max_hot_count=8,
                  exclude_hot=False):
        """
        综合推荐算法

        参数:
            exclude_long_missing: 是否排除长期未出的数字
            long_missing_threshold: 长期未出阈值（超过N期未出）
            hot_weight: 热度权重
            trend_weight: 趋势权重
            balance_weight: 均衡权重（避免所有热号）
            prefer_hot: 是否优先热号
            min_hot_count: 至少选N个热号
            max_hot_count: 最多选N个热号
            exclude_hot: 是否排除热号（可选，避免追热）
        """
        freq = self.get_frequency()
        miss = self.get_missing()
        trend = self.get_trend()

        # 1. 计算综合分数
        scores = {}
        freq_values = list(freq.values())
        max_freq = max(freq_values)
        min_freq = min(freq_values)

        for n in self.all_numbers:
            # 热度分（归一化0-100）
            heat_score = (freq[n] - min_freq) / (max_freq - min_freq + 1) * 100

            # 趋势分
            t = trend.get(n, {'trend': 'stable', 'diff': 0})
            if t['trend'] == 'up':
                trend_score = 60 + t['diff'] * 100
            elif t['trend'] == 'down':
                trend_score = 40 + t['diff'] * 100
            else:
                trend_score = 50

            # 遗漏分（太久没出给低分，但超长遗漏反而回调概率增加）
            m = miss.get(n, 0)
            if m == 0:
                miss_score = 100  # 上期刚出
            elif m <= 3:
                miss_score = 80 - m * 10  # 遗漏不严重
            elif m <= 7:
                miss_score = 60 - (m - 3) * 5  # 遗漏较大
            else:
                miss_score = 40  # 超长遗漏，回调概率增加但不追

            # 综合分数
            score = (heat_score * hot_weight +
                    trend_score * trend_weight +
                    miss_score * balance_weight)

            scores[n] = {
                'num': n,
                'heat_score': round(heat_score, 1),
                'trend_score': round(trend_score, 1),
                'miss_score': round(miss_score, 1),
                'total_score': round(score, 1),
                'recent_count': freq[n],
                'missing': miss.get(n, 0),
                'trend': t['trend']
            }

        # 2. 排序
        sorted_nums = sorted(scores.items(), key=lambda x: x[1]['total_score'], reverse=True)

        # 3. 过滤
        candidates = []
        for num, info in sorted_nums:
            # 排除长期未出
            if exclude_long_missing and miss.get(num, 0) >= long_missing_threshold:
                continue
            # 排除热号（可选）
            if exclude_hot and freq.get(num, 0) >= self.get_hot_threshold():
                continue
            candidates.append((num, info))

        # 4. 选号策略
        # 默认选热度前几的
        hot_candidates = [(n, i) for n, i in candidates if i['trend'] != 'down']
        hot_candidates.sort(key=lambda x: x[1]['heat_score'], reverse=True)

        selected = []
        if prefer_hot:
            # 优先从热号中选
            selected = hot_candidates[:max_hot_count]
            # 补充一些均衡的
            remaining = [(n, i) for n, i in candidates if (n, i) not in selected]
            remaining.sort(key=lambda x: x[1]['total_score'], reverse=True)
            selected.extend(remaining[:5])
        else:
            selected = candidates[:10]

        selected.sort(key=lambda x: x[1]['total_score'], reverse=True)
        return selected[:12], scores

    # ========== 多玩法推荐 ==========

    def recommend_by_play(self, play_type='选二', **kwargs):
        """根据玩法推荐"""
        top, scores = self.recommend(**kwargs)

        if play_type in ['选一', '选二', '选三', '选四']:
            count_map = {'选一': 1, '选二': 2, '选三': 3, '选四': 4}
            n = count_map.get(play_type, 2)
            return top[:n]
        elif play_type == '选五':
            return top[:5]
        elif play_type == '选八':
            return top[:8]
        return top

    # ========== 名家战绩分析 ==========

    def analyze_mingjia_performance(self, mingjia_data):
        """
        分析名家战绩
        mingjia_data: 名家推荐记录列表
        """
        if not mingjia_data:
            return {}

        results = {}
        for record in mingjia_data:
            name = record.get('name', '未知')
            rec_nums = set(record.get('recommended_numbers', '').split(','))
            actual_nums = set(record.get('hit_details', '').split(',')) if record.get('hit_details') else set()

            # 命中率
            hit_count = record.get('hit_count', 0)
            total_recommend = record.get('total_recommend', 1)

            # 近期表现
            recent_hits = record.get('recent_hits', [])  # 最近N期的命中情况

            # 综合评估
            stability = self._calc_stability(recent_hits)
            recent_trend = self._calc_recent_trend(recent_hits)

            results[name] = {
                'total_hits': hit_count,
                'total_recommend': total_recommend,
                'hit_rate': round(hit_count / max(total_recommend, 1) * 100, 1),
                'stability': stability,
                'recent_trend': recent_trend,
                'is_hot': recent_trend == 'rising',
                'is_recovering': recent_trend == 'recovering'
            }

        return results

    def _calc_stability(self, recent_hits):
        """计算稳定性（命中率的波动）"""
        if not recent_hits or len(recent_hits) < 3:
            return 'unknown'
        variance = sum((h - sum(recent_hits)/len(recent_hits))**2 for h in recent_hits) / len(recent_hits)
        if variance < 0.1:
            return 'high'
        elif variance < 0.3:
            return 'medium'
        return 'low'

    def _calc_recent_trend(self, recent_hits):
        """计算近期趋势"""
        if not recent_hits or len(recent_hits) < 3:
            return 'unknown'
        recent = recent_hits[-3:]
        older = recent_hits[-6:-3] if len(recent_hits) >= 6 else recent_hits[:-3]
        if not older:
            return 'unknown'
        recent_avg = sum(recent) / len(recent)
        older_avg = sum(older) / len(older)
        if recent_avg > older_avg * 1.2:
            return 'rising'
        elif recent_avg < older_avg * 0.8:
            return 'falling'
        return 'stable'

    # ========== 可视化数据 ==========

    def get_heatmap_data(self):
        """热力图数据（80个数字的频率）"""
        freq = self.get_frequency()
        return [{'num': n, 'freq': freq[n]} for n in sorted(freq.keys(), key=lambda x: int(x))]

    def get_miss_chart_data(self):
        """遗漏走势图数据"""
        miss_over_time = []
        for i in range(min(30, len(self.data))):
            day_data = self.data[i:]
            miss = {}
            for n in self.all_numbers:
                appear_idx = None
                for j, d in enumerate(day_data):
                    if n in d['numbers']:
                        appear_idx = j
                        break
                miss[n] = appear_idx if appear_idx is not None else len(day_data)
            miss_over_time.append({
                'period': f"近{i+1}期",
                'data': miss
            })
        return miss_over_time

    def get_prediction_summary(self, **kwargs):
        """预测摘要（用于展示）"""
        top12, scores = self.recommend(**kwargs)
        freq = self.get_frequency()
        miss = self.get_missing()
        trend = self.get_trend()

        hot_nums = sorted(freq.items(), key=lambda x: x[1], reverse=True)[:10]
        cold_nums = sorted(freq.items(), key=lambda x: x[1])[:10]
        long_missing = self.get_long_missing(kwargs.get('long_missing_threshold', 5))

        return {
            'top_recommend': [{'num': n, **info} for n, info in top12],
            'hot_nums': [{'num': n, 'count': c} for n, c in hot_nums],
            'cold_nums': [{'num': n, 'count': c} for n, c in cold_nums],
            'long_missing': [{'num': n, 'missing': miss.get(n, 0)} for n in long_missing],
            'scores': scores,
            'all_scores': sorted(scores.items(), key=lambda x: x[1]['total_score'], reverse=True)
        }


if __name__ == '__main__':
    analyzer = K8Analyzer(limit=100)
    summary = analyzer.get_prediction_summary()
    print("TOP推荐:", [x['num'] for x in summary['top_recommend']])
    print("热号:", [x['num'] for x in summary['hot_nums']])
    print("冷号:", [x['num'] for x in summary['cold_nums']])
    print("长遗漏:", [x['num'] for x in summary['long_missing']])
