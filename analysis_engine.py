"""
快乐8预测分析引擎 v2.0
基于真实数据分析结论重构

核心发现:
1. 遗漏回补无效 - 遗漏任何期数后出现率始终~25%
2. 重号概率无效 - 高/低概率号重号率无差异
3. 近期热度无效 - 热号策略败给随机
4. 唯一真实规律: 重号数4-6占68%, 和值约808, 奇偶约10:10

设计思路:
- 不"预测"号码（不可能），而是用约束过滤极端情况
- Monte Carlo生成 + 多重过滤
- 名家推荐分析作为辅助参考
"""

import sqlite3
import random
import os
from collections import Counter, defaultdict
from typing import List, Dict, Set, Tuple, Optional

# 兼容本地开发和 Streamlit Cloud 部署
def _get_db_path():
    if os.path.exists("/mount/src/lotto-k8"):
        # Streamlit Cloud 部署环境
        return "/mount/src/lotto-k8/data/k8.db"
    # 本地开发
    return os.path.join(os.path.dirname(__file__), "data", "k8.db")

DB_PATH = _get_db_path()
random.seed()

# ============ 数据加载 ============

def get_data(n: int = 100):
    """获取最近N期数据 [0]=最新期"""
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT expect, numbers FROM kaijiang ORDER BY expect DESC LIMIT ?", (n,))
    rows = c.fetchall()
    conn.close()
    return [(expect, [int(x) for x in nums.split(',')]) for expect, nums in rows]

def get_all_data():
    """获取全部数据"""
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT expect, numbers FROM kaijiang ORDER BY expect DESC")
    rows = c.fetchall()
    conn.close()
    return [(expect, [int(x) for x in nums.split(',')]) for expect, nums in rows]

# ============ 统计分析（结构规律）============

def calc_misses(data: List) -> Dict[int, int]:
    """计算每个号当前遗漏值"""
    misses = {}
    for n in range(1, 81):
        for i, (_, balls) in enumerate(data):
            if n in balls:
                misses[n] = i
                break
        else:
            misses[n] = len(data)
    return misses

def calc_recent_freq(data: List, n_periods: int) -> Dict[int, int]:
    """近N期每个号出现次数"""
    freq = Counter()
    for _, balls in data[:n_periods]:
        freq.update(balls)
    return dict(freq)

def calc_repeat_counts(data: List, n_periods: int = 100) -> List[int]:
    """重号数序列（每期与下期的重号个数）"""
    repeats = []
    for i in range(min(n_periods, len(data) - 1)):
        prev = set(data[i + 1][1])
        curr = set(data[i][1])
        repeats.append(len(prev & curr))
    return repeats

def calc_sum_stats(data: List, n_periods: int = 100) -> Dict:
    """和值统计"""
    sums = [sum(balls) for _, balls in data[:n_periods]]
    mean = sum(sums) / len(sums)
    variance = sum((s - mean) ** 2 for s in sums) / len(sums)
    return {
        'mean': mean,
        'std': variance ** 0.5,
        'p10': sorted(sums)[len(sums)//10],
        'p90': sorted(sums)[-len(sums)//10],
        'min': min(sums),
        'max': max(sums),
    }

def calc_odd_stats(data: List, n_periods: int = 100) -> Dict:
    """奇偶统计"""
    odd_counts = [sum(1 for b in balls if b % 2 == 1) for _, balls in data[:n_periods]]
    return {
        'mean': sum(odd_counts) / len(odd_counts),
        'p10': sorted(odd_counts)[len(odd_counts)//10],
        'p90': sorted(odd_counts)[-len(odd_counts)//10],
    }

def calc_zone_stats(data: List, n_periods: int = 100) -> Dict[str, Dict]:
    """各区间出号统计"""
    zones = {
        '01-20': (1, 20),
        '21-40': (21, 40),
        '41-60': (41, 60),
        '61-80': (61, 80),
    }
    result = {}
    for zname, (z_start, z_end) in zones.items():
        counts = [sum(1 for b in balls if z_start <= b <= z_end) for _, balls in data[:n_periods]]
        result[zname] = {
            'mean': sum(counts) / len(counts),
            'p10': sorted(counts)[len(counts)//10],
            'p90': sorted(counts)[-len(counts)//10],
        }
    return result

def classify_hot_cold(data: List, n_periods: int = 10) -> Dict[str, List[int]]:
    """冷热分类"""
    freq = calc_recent_freq(data, n_periods)
    hot = [n for n in range(1, 81) if freq.get(n, 0) >= 3]
    warm = [n for n in range(1, 81) if freq.get(n, 0) in (1, 2)]
    cold = [n for n in range(1, 81) if freq.get(n, 0) == 0]
    return {'hot': hot, 'warm': warm, 'cold': cold}

# ============ 过滤器 ============

class K8Filter:
    """过滤引擎 - 基于历史统计规律设定约束"""
    
    def __init__(self, data: List):
        self.data = data
        self.misses = calc_misses(data)
        self.sum_stats = calc_sum_stats(data, 200)
        self.odd_stats = calc_odd_stats(data, 200)
        self.zone_stats = calc_zone_stats(data, 200)
        self.repeat_dist = Counter(calc_repeat_counts(data, 500))
        self.hotcold = classify_hot_cold(data, 10)
        self.prev = set(data[0][1]) if data else set()
    
    def set_constraints(self,
                        min_sum: int = None, max_sum: int = None,
                        min_odd: int = None, max_odd: int = None,
                        min_zone: Dict[str, int] = None, max_zone: Dict[str, int] = None,
                        max_consecutive: int = None,
                        max_miss_exclude: int = None,
                        force_repeat_min: int = None,
                        force_repeat_max: int = None):
        """设置过滤约束"""
        self.min_sum = min_sum if min_sum is not None else int(self.sum_stats['p10'])
        self.max_sum = max_sum if max_sum is not None else int(self.sum_stats['p90'])
        self.min_odd = min_odd if min_odd is not None else int(self.odd_stats['p10'])
        self.max_odd = max_odd if max_odd is not None else int(self.odd_stats['p90'])
        self.max_consecutive = max_consecutive
        self.max_miss_exclude = max_miss_exclude  # 超过N期未出则排除
        self.force_repeat_min = force_repeat_min  # 强制选几个重号
        self.force_repeat_max = force_repeat_max  # 重号不超过几个
        
        # 区间约束
        zones = {'01-20': (1,20), '21-40': (21,40), '41-60': (41,60), '61-80': (61,80)}
        self.zone_min = {}
        self.zone_max = {}
        for zname, (zs, ze) in zones.items():
            self.zone_min[zname] = min_zone.get(zname, 0) if min_zone else 0
            self.zone_max[zname] = max_zone.get(zname, 99) if max_zone else 99
    
    def check(self, numbers: List[int]) -> Tuple[bool, List[str]]:
        """检查一组号码是否满足所有约束，返回(是否通过, 失败原因)"""
        reasons = []
        nset = set(numbers)
        
        # 和值
        s = sum(nset)
        if not (self.min_sum <= s <= self.max_sum):
            reasons.append(f"和值{s}不在[{self.min_sum},{self.max_sum}]")
        
        # 奇偶
        odd_cnt = sum(1 for n in nset if n % 2 == 1)
        if not (self.min_odd <= odd_cnt <= self.max_odd):
            reasons.append(f"奇数{odd_cnt}个不在[{self.min_odd},{self.max_odd}]")
        
        # 区间
        zones = [('01-20', 1, 20), ('21-40', 21, 40), ('41-60', 41, 60), ('61-80', 61, 80)]
        for zname, zs, ze in zones:
            cnt = sum(1 for n in nset if zs <= n <= ze)
            if not (self.zone_min[zname] <= cnt <= self.zone_max[zname]):
                reasons.append(f"{zname}区{cnt}个不在[{self.zone_min[zname]},{self.zone_max[zname]}]")
        
        # 连号
        if self.max_consecutive:
            sorted_n = sorted(nset)
            max_consec = 0
            curr_consec = 1
            for i in range(1, len(sorted_n)):
                if sorted_n[i] == sorted_n[i-1] + 1:
                    curr_consec += 1
                    max_consec = max(max_consec, curr_consec)
                else:
                    curr_consec = 1
            if max_consec > self.max_consecutive:
                reasons.append(f"连号{max_consec}个超过{self.max_consecutive}")
        
        # 遗漏过滤
        if self.max_miss_exclude:
            for n in nset:
                if self.misses.get(n, 999) > self.max_miss_exclude:
                    reasons.append(f"{n:02d}遗漏{self.misses[n]}期超过{self.max_miss_exclude}")
        
        # 重号约束
        if self.prev:
            repeat_cnt = len(nset & self.prev)
            if self.force_repeat_min is not None and repeat_cnt < self.force_repeat_min:
                reasons.append(f"重号{repeat_cnt}个少于{self.force_repeat_min}")
            if self.force_repeat_max is not None and repeat_cnt > self.force_repeat_max:
                reasons.append(f"重号{repeat_cnt}个多于{self.force_repeat_max}")
        
        return len(reasons) == 0, reasons
    
    def passes_basic_check(self, numbers: List[int]) -> bool:
        """快速检查是否可能通过（宽松范围，避免误杀）"""
        nset = set(numbers)
        # 和值宽松检查：任意8号码和值范围约36-612
        s = sum(nset)
        if not (36 <= s <= 612):
            return False
        # 奇偶宽松检查
        odd_cnt = sum(1 for n in nset if n % 2 == 1)
        if not (0 <= odd_cnt <= 8):
            return False
        return True

# ============ 推荐生成器 ============

class K8Recommender:
    """
    推荐生成器 v2.0
    
    策略说明:
    - 纯随机: 对照基准
    - 约束随机: 在统计约束下随机生成
    - 重号策略: 优先从上期号码中选
    - 冷门策略: 优先选近期低频号
    - 过滤生成: 先生成再过滤
    """
    
    def __init__(self, data: List, all_data: List = None):
        self.data = data
        self.all_data = all_data or data
        self.filter = K8Filter(data)
        self.prev = set(data[0][1]) if data else set()
        self.recent_freq_10 = calc_recent_freq(data, 10)
        self.recent_freq_20 = calc_recent_freq(data, 20)
        self.misses = calc_misses(data)
        
        # 设置默认约束
        self.filter.set_constraints()
    
    def set_filter(self, **kwargs):
        """更新过滤约束"""
        self.filter.set_constraints(**kwargs)
    
    # --- 策略1: 纯随机基准 ---
    def strategy_random(self, pick_count: int = 8, n_trials: int = 100) -> Dict:
        """纯随机基准，对照组"""
        results = []
        for _ in range(n_trials):
            nums = sorted(random.sample(range(1, 81), pick_count))
            ok, reasons = self.filter.check(nums)
            if ok:
                results.append(nums)
        
        # 额外随机采样
        while len(results) < 50:
            nums = sorted(random.sample(range(1, 81), pick_count))
            if self.filter.passes_basic_check(nums):
                results.append(nums)
            if len(results) >= 50:
                break
        
        if not results:
            results = [sorted(random.sample(range(1, 81), pick_count)) for _ in range(50)]
        
        # 统计和值/奇偶分布
        sums = [sum(r) for r in results]
        odds = [sum(1 for n in r if n % 2 == 1) for r in results]
        sums_mean = sum(sums) / len(sums)
        repeat_counts = [len(set(r) & self.prev) for r in results]

        return {
            'strategy': '纯随机基准',
            'strategy_desc': '纯随机选号，作为其他策略的对照基准',
            'samples': results[:20],
            'total_samples': len(results),
            'sum_mean': sums_mean,
            'sum_std': (sum((s - sums_mean)**2 for s in sums) / len(sums)) ** 0.5,
            'odd_mean': sum(odds) / len(odds),
            'repeat_mean': sum(repeat_counts) / len(repeat_counts),
            'repeat_dist': dict(Counter(repeat_counts)),
        }
    
    def strategy_constrained_random(self, pick_count: int = 8, n_trials: int = 500) -> Dict:
        """
        在统计约束下随机生成推荐
        约束基于: 和值用(p10,p90)、奇偶用(p10,p90)，对任意选号数量都适配
        对于非20码的情况，约束值按选号数量比例换算
        """
        # 对于非20码的选号，将20码的历史约束按比例换算
        # 20码历史均值: sum=804, odd=10
        target_sum = 804 * (pick_count / 20)
        target_odd = 10 * (pick_count / 20)
        # 8码的合理范围约为 均值+/-1.5个标准差
        sum_std_estimate = 95 * (pick_count / 20)
        odd_std_estimate = 5 * (pick_count / 20)

        scale = pick_count / 20
        min_sum = int(target_sum - 1.5 * sum_std_estimate)
        max_sum = int(target_sum + 1.5 * sum_std_estimate)
        min_odd = int(target_odd - 1.5 * odd_std_estimate)
        max_odd = int(target_odd + 1.5 * odd_std_estimate)

        # 动态调整n_trials：如果约束很宽，减少尝试次数；很严，增加
        dynamic_trials = min(n_trials * 3, 2000)
        results = []
        for _ in range(dynamic_trials):
            nums = sorted(random.sample(range(1, 81), pick_count))
            nset = set(nums)
            s = sum(nset)
            odd_cnt = sum(1 for n in nset if n % 2 == 1)
            if min_sum <= s <= max_sum and min_odd <= odd_cnt <= max_odd:
                results.append(nums)
                if len(results) >= n_trials:
                    break

        if not results:
            # 放宽约束再试一次
            min_sum = int(target_sum - 2.5 * sum_std_estimate)
            max_sum = int(target_sum + 2.5 * sum_std_estimate)
            min_odd = max(0, int(target_odd - 2.5 * odd_std_estimate))
            max_odd = min(pick_count, int(target_odd + 2.5 * odd_std_estimate))
            for _ in range(dynamic_trials):
                nums = sorted(random.sample(range(1, 81), pick_count))
                nset = set(nums)
                s = sum(nset)
                odd_cnt = sum(1 for n in nset if n % 2 == 1)
                if min_sum <= s <= max_sum and min_odd <= odd_cnt <= max_odd:
                    results.append(nums)
                    if len(results) >= n_trials:
                        break

        if not results:
            return {
                'strategy': '约束随机',
                'strategy_desc': f'约束太严格，和值[{min_sum},{max_sum}]、奇偶[{min_odd},{max_odd}]无法生成样本',
                'samples': [],
                'total_candidates': dynamic_trials,
                'total_samples': 0,
                'filter_pass_rate': 0.0,
                'sum_mean': 0,
                'sum_std': 0,
                'odd_mean': 0,
                'repeat_mean': 0,
                'repeat_dist': {},
                'error': f'约束太严格，和值范围[{min_sum},{max_sum}]、奇偶范围[{min_odd},{max_odd}]无法生成{pick_count}码样本，请放宽约束',
            }

        sums = [sum(r) for r in results]
        odds = [sum(1 for n in r if n % 2 == 1) for r in results]
        repeat_counts = [len(set(r) & self.prev) for r in results]
        sums_mean = sum(sums) / len(results)

        return {
            'strategy': '约束随机',
            'strategy_desc': f'基于历史统计约束生成，和值约{min_sum}-{max_sum}、奇偶约{min_odd}-{max_odd}',
            'samples': results[:20],
            'total_candidates': dynamic_trials,
            'total_samples': len(results),
            'filter_pass_rate': len(results) / dynamic_trials * 100,
            'sum_mean': sums_mean,
            'sum_std': (sum((s - sums_mean)**2 for s in sums) / len(sums)) ** 0.5,
            'odd_mean': sum(odds) / len(odds),
            'repeat_mean': sum(repeat_counts) / len(repeat_counts),
            'repeat_dist': dict(Counter(repeat_counts)),
        }
    
    # --- 策略3: 重号策略 ---
    def strategy_repeat(self, pick_count: int = 8, n_trials: int = 500,
                        repeat_ratio: float = 0.5) -> Dict:
        """
        重号策略：固定比例从上期号码中选
        repeat_ratio=0.5 表示一半从重号中选
        """
        repeat_n = int(pick_count * repeat_ratio)
        new_n = pick_count - repeat_n
        
        prev_sorted = sorted(self.prev, key=lambda x: self.recent_freq_10.get(x, 0), reverse=True)
        prev_candidates = prev_sorted[:repeat_n * 2]  # 扩大候选
        
        results = []
        for _ in range(n_trials * 3):
            # 从上期号码中选
            if len(prev_candidates) >= repeat_n:
                repeat_pick = set(random.sample(prev_candidates, repeat_n))
            else:
                repeat_pick = set(prev_candidates)
            
            # 从非重号中选
            not_prev = [n for n in range(1, 81) if n not in self.prev]
            not_prev_sorted = sorted(not_prev, key=lambda x: self.recent_freq_10.get(x, 0), reverse=True)
            new_pick = set(random.sample(not_prev_sorted[:new_n * 3], min(new_n, len(not_prev_sorted))))
            
            nums = sorted(repeat_pick | new_pick)
            if len(nums) < pick_count:
                more = [n for n in range(1, 81) if n not in nums]
                nums = sorted(nums | set(random.sample(more, pick_count - len(nums))))
            
            ok, reasons = self.filter.check(nums)
            if ok:
                results.append(sorted(nums))
                if len(results) >= n_trials:
                    break
        
        if not results:
            results = [sorted(list(self.prev)[:repeat_n] + random.sample([n for n in range(1,81) if n not in self.prev], new_n)) for _ in range(50)]

        if not results:
            return {
                'strategy': f'重号策略({repeat_n}重+{new_n}新)',
                'strategy_desc': '无法生成有效样本',
                'samples': [],
                'total_samples': 0,
                'sum_mean': 0,
                'odd_mean': 0,
                'repeat_mean': 0,
                'repeat_dist': {},
                'prev_hot': [],
                'error': '无法生成样本',
            }

        sums = [sum(r) for r in results]
        odds = [sum(1 for n in r if n % 2 == 1) for r in results]
        repeat_counts = [len(set(r) & self.prev) for r in results]
        sums_mean = sum(sums) / len(results)

        return {
            'strategy': f'重号策略({repeat_n}重+{new_n}新)',
            'strategy_desc': f'固定选{repeat_n}个上期号码 + {new_n}个新号，基于重号统计规律(均值约5个)',
            'samples': results[:20],
            'total_samples': len(results),
            'sum_mean': sums_mean,
            'odd_mean': sum(odds) / len(odds),
            'repeat_mean': sum(repeat_counts) / len(repeat_counts),
            'repeat_dist': dict(Counter(repeat_counts)),
            'prev_hot': prev_sorted[:10],
        }
    
    # --- 策略4: 均衡配置 ---
    def strategy_balanced(self, pick_count: int = 8, n_trials: int = 500) -> Dict:
        """
        均衡配置：每区选2个 + 约束过滤
        """
        results = []
        for _ in range(n_trials * 5):
            nums = set()
            for zs, ze in [(1, 20), (21, 40), (41, 60), (61, 80)]:
                zone_nums = list(range(zs, ze + 1))
                nums.update(random.sample(zone_nums, 2))
            
            # 如果不够，从剩余随机补
            remaining = [n for n in range(1, 81) if n not in nums]
            nums.update(random.sample(remaining, max(0, pick_count - len(nums))))
            
            nums = sorted(list(nums))[:pick_count]
            ok, reasons = self.filter.check(nums)
            if ok:
                results.append(nums)
                if len(results) >= n_trials:
                    break
        
        if not results:
            results = [sorted(random.sample(range(1, 81), pick_count)) for _ in range(50)]

        if not results:
            return {
                'strategy': '均衡配置',
                'strategy_desc': '无法生成有效样本',
                'samples': [],
                'total_samples': 0,
                'sum_mean': 0,
                'odd_mean': 0,
                'repeat_mean': 0,
                'repeat_dist': {},
                'zone_avg': {},
                'error': '无法生成样本',
            }

        sums = [sum(r) for r in results]
        odds = [sum(1 for n in r if n % 2 == 1) for r in results]
        repeat_counts = [len(set(r) & self.prev) for r in results]
        sums_mean = sum(sums) / len(results)
        zone_dists = []
        for r in results:
            zd = {}
            for zname, zs, ze in [('01-20',1,20), ('21-40',21,40), ('41-60',41,60), ('61-80',61,80)]:
                zd[zname] = sum(1 for n in r if zs <= n <= ze)
            zone_dists.append(zd)
        
        return {
            'strategy': '均衡配置',
            'strategy_desc': '每区均匀选号(2个/区)，避免号码过度集中',
            'samples': results[:20],
            'total_samples': len(results),
            'sum_mean': sums_mean,
            'odd_mean': sum(odds) / len(odds),
            'repeat_mean': sum(repeat_counts) / len(repeat_counts),
            'repeat_dist': dict(Counter(repeat_counts)),
            'zone_avg': {
                '01-20': sum(z['01-20'] for z in zone_dists) / len(zone_dists),
                '21-40': sum(z['21-40'] for z in zone_dists) / len(zone_dists),
                '41-60': sum(z['41-60'] for z in zone_dists) / len(zone_dists),
                '61-80': sum(z['61-80'] for z in zone_dists) / len(zone_dists),
            },
        }

    # --- 胆拖策略 ---
    def strategy_dan_two(self, pick_count: int = 8, n_trials: int = 100,
                         n_dan: int = 2) -> Dict:
        """
        胆拖策略: 选2个胆 + 拖码补足
        胆来自近期热号（近10期出现≥3次的号码），拖来自剩余号码池

        胆拖约束（针对8码的比例化版本）：
        - 和值: 8/20比例，约321(±72)，即 249-393
        - 奇偶: 约4个(±2)，即 2-6个
        - 重号: 优先2-4个（来自上期热号）

        n_dan: 胆的个数，默认2个
        """
        results = []

        # 计算8码比例化约束（基于20码历史统计）
        s_mean = self.filter.sum_stats['mean'] * (pick_count / 20)
        s_std = self.filter.sum_stats['std'] * (pick_count / 20)
        dan_min_sum = int(s_mean - 1.5 * s_std)
        dan_max_sum = int(s_mean + 1.5 * s_std)

        o_p10 = int(self.filter.odd_stats['p10'] * (pick_count / 20))
        o_p90 = int(self.filter.odd_stats['p90'] * (pick_count / 20))

        hot = self.filter.hotcold['hot']
        all_nums = set(range(1, 81))

        if len(hot) < n_dan:
            dan_pool = list(all_nums)
        else:
            dan_pool = hot

        tuo_pool_base = all_nums - set(dan_pool)

        for _ in range(n_trials * 5):
            dans = set(random.sample(dan_pool, min(n_dan, len(dan_pool))))

            tuo_pool = list(tuo_pool_base - dans)
            if len(tuo_pool) < pick_count - n_dan:
                continue

            tuos = set(random.sample(tuo_pool, pick_count - n_dan))
            nums = sorted(list(dans | tuos))

            if len(nums) != pick_count:
                continue

            # 胆拖专用约束检查（比例化，不依赖 filter 的20码范围）
            nset = set(nums)
            s = sum(nset)
            odd_cnt = sum(1 for n in nset if n % 2 == 1)

            if not (dan_min_sum <= s <= dan_max_sum):
                continue
            if not (o_p10 <= odd_cnt <= o_p90):
                continue

            dans_sorted = sorted(list(dans))
            tuos_sorted = sorted(list(tuos))
            results.append({
                'numbers': nums,
                'dan': dans_sorted,
                'tuo': tuos_sorted,
            })
            if len(results) >= n_trials:
                break

        if not results:
            return {
                'strategy': f'胆拖({n_dan}胆)',
                'strategy_desc': '无法生成有效样本',
                'samples': [],
                'total_samples': 0,
                'sum_mean': 0,
                'odd_mean': 0,
                'repeat_mean': 0,
                'repeat_dist': {},
                'error': '无法生成样本',
            }

        sums = [sum(r['numbers']) for r in results]
        odds = [sum(1 for n in r['numbers'] if n % 2 == 1) for r in results]
        repeat_counts = [len(set(r['numbers']) & self.filter.prev) for r in results]

        return {
            'strategy': f'胆拖({n_dan}胆)',
            'strategy_desc': f'选{n_dan}个胆码(来自近期热号)+{pick_count-n_dan}个拖码，胆中则拖配',
            'samples': [r['numbers'] for r in results],
            'sample_dan_tuo': [(r['dan'], r['tuo']) for r in results],
            'total_samples': len(results),
            'sum_mean': sum(sums) / len(sums),
            'odd_mean': sum(odds) / len(odds),
            'repeat_mean': sum(repeat_counts) / len(repeat_counts),
            'repeat_dist': dict(Counter(repeat_counts)),
            'dan_nums': sorted(set().union(*[set(r['dan']) for r in results])),
        }

    # --- 策略5: 过滤生成 ---
    def generate_with_filter(self, pick_count: int = 8, n_trials: int = 1000) -> List[List[int]]:
        """
        大量生成 + 严格过滤
        """
        results = []
        for _ in range(n_trials * 3):
            nums = sorted(random.sample(range(1, 81), pick_count))
            ok, reasons = self.filter.check(nums)
            if ok:
                results.append(nums)
        
        return results[:n_trials]
    
    # --- 综合分析 ---
    def full_analysis(self) -> Dict:
        """完整统计分析"""
        sum_stats = calc_sum_stats(self.data, 100)
        odd_stats = calc_odd_stats(self.data, 100)
        zone_stats = calc_zone_stats(self.data, 100)
        repeat_dist = Counter(calc_repeat_counts(self.data, 200))
        hotcold = classify_hot_cold(self.data, 10)
        
        # 重号分布
        total_repeats = sum(repeat_dist.values())
        repeat_probs = {k: v / total_repeats * 100 for k, v in sorted(repeat_dist.items())}
        
        # 和值历史分布
        sums_100 = [sum(balls) for _, balls in self.data[:100]]
        
        return {
            'latest_expect': self.data[0][0] if self.data else None,
            'next_expect': str(int(self.data[0][0]) + 1) if self.data else None,
            'last_numbers': sorted(self.data[0][1]) if self.data else [],
            'prev_numbers': sorted(self.data[1][1]) if len(self.data) > 1 else [],
            'total_periods': len(self.data),
            
            # 遗漏
            'misses': self.misses,
            'long_missing': [(n, mv) for n, mv in sorted(self.misses.items(), key=lambda x: -x[1]) if mv >= 5],
            
            # 冷热
            'hot_nums': hotcold['hot'],
            'warm_nums': hotcold['warm'],
            'cold_nums': hotcold['cold'],
            
            # 和值
            'sum_stats': sum_stats,
            'recent_sums': sums_100,
            
            # 奇偶
            'odd_stats': odd_stats,
            
            # 区间
            'zone_stats': zone_stats,
            
            # 重号规律
            'repeat_dist': repeat_probs,
            'repeat_mean': sum(k * v for k, v in repeat_dist.items()) / total_repeats,
            'repeat_4to6_pct': sum(v for k, v in repeat_dist.items() if 4 <= k <= 6) / total_repeats * 100,
            
            # 理论基准
            'theory': {
                'expect_hits': 8 * 20 / 80,  # 2.0
                'expect_repeat': 20 * 20 / 80,  # 5.0
            }
        }
    
    # ============ 回测系统 ============

    def backtest_strategy(self, strategy_name: str, pick_count: int = 8,
                          n_periods: int = 30, n_samples: int = 30,
                          filter_kwargs: Dict = None, n_dan: int = 2) -> Dict:
        """
        真实历史回测: 用每个历史时间点的"过去"数据预测"当期"，对比真实结果。
        
        strategy_name: 'constrained_random' | 'repeat' | 'balanced' | 'pure_random'
        filter_kwargs: 过滤约束参数（会应用到每个回测周期）
        """
        if filter_kwargs is None:
            filter_kwargs = {}

        detail_rows = []   # 每期明细
        summary_hits = []  # 每期命中数列表

        for i in range(n_periods):
            if i + 3 >= len(self.data):
                break

            # 训练数据: 用更早的数据预测当前
            train_data = self.data[i + 1:]
            if len(train_data) < 10:
                continue

            # 创建回测用的 Recommender（基于训练数据）
            rec = K8Recommender(train_data, self.all_data)

            # 应用过滤约束:
            # constrained_random: 用训练数据自身的 p10/p90 统计约束（随历史数据自适应）
            # 其他策略: 用 DEFAULT 约束（也基于训练数据统计）
            if filter_kwargs and strategy_name == 'constrained_random':
                sf = rec.filter
                rec.set_filter(
                    min_sum=int(sf.sum_stats['p10']),
                    max_sum=int(sf.sum_stats['p90']),
                    min_odd=int(sf.odd_stats['p10']),
                    max_odd=int(sf.odd_stats['p90']),
                )
            else:
                rec.set_filter()

            actual_set = set(self.data[i][1])
            actual_sorted = sorted(self.data[i][1])
            period_id = self.data[i][0]

            # 根据策略生成预测
            if strategy_name == 'constrained_random':
                result = rec.strategy_constrained_random(pick_count=pick_count, n_trials=n_samples)
            elif strategy_name == 'repeat':
                result = rec.strategy_repeat(pick_count=pick_count, n_trials=n_samples, repeat_ratio=0.5)
            elif strategy_name == 'balanced':
                result = rec.strategy_balanced(pick_count=pick_count, n_trials=n_samples)
            elif strategy_name == 'dan_two':
                result = rec.strategy_dan_two(pick_count=pick_count, n_trials=n_samples, n_dan=n_dan)
            else:  # pure_random
                result = rec.strategy_random(pick_count=pick_count, n_trials=n_samples)

            samples = result.get('samples', [])
            if not samples:
                continue

            # 对每个样本计算命中数
            sample_hits_list = [len(set(s) & actual_set) for s in samples]
            avg_hits = sum(sample_hits_list) / len(sample_hits_list)
            max_hits = max(sample_hits_list)

            # 统计各命中数的样本占比
            hit_dist = dict(Counter(sample_hits_list))
            hit_pct = {k: round(v / len(sample_hits_list) * 100, 1) for k, v in sorted(hit_dist.items())}

            summary_hits.append(avg_hits)

            detail_rows.append({
                '期号': period_id,
                '预测均值': round(avg_hits, 2),
                '最高命中': max_hits,
                '样本数': len(samples),
                '和值': sum(actual_sorted),
                '奇偶': f"{sum(1 for n in actual_sorted if n % 2 == 1)}:{sum(1 for n in actual_sorted if n % 2 == 0)}",
                '命中分布': hit_pct,
                '实际号码': actual_sorted,
            })

        if not summary_hits:
            return {'error': '数据不足，无法回测', 'detail': [], 'summary': {}}

        n = len(summary_hits)
        avg_hits = sum(summary_hits) / n
        # 理论均值: pick_count * 20/80 = pick_count / 4
        theory_hits = pick_count / 4
        vs_random = avg_hits - theory_hits

        # 统计分布
        hit_dist_all = Counter([round(h) for h in summary_hits])

        return {
            'detail': detail_rows,
            'summary': {
                'n_periods': n,
                'avg_hits': round(avg_hits, 2),
                'theory_hits': round(theory_hits, 2),
                'vs_random': round(vs_random, 3),
                'hit_dist': dict(sorted(hit_dist_all.items())),
                'max_hits_in_period': max(hit_dist_all.keys()),
            }
        }


# ============ 名家推荐分析 ============

def get_mingjia_data(days: int = 30) -> List[Dict]:
    """从数据库读取名家推荐"""
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        SELECT name, expect, recommended_numbers, hit_count, title
        FROM mingjia
        ORDER BY date DESC, name
        LIMIT 500
    """)
    rows = c.fetchall()
    conn.close()
    return [{'name': r[0], 'expect': r[1], 'rec_nums': r[2], 'hit_count': r[3], 'hit_details': r[4]} for r in rows]

def analyze_mingjia(mingjia_data: List[Dict], all_data: List) -> Dict:
    """分析名家表现"""
    if not mingjia_data:
        return {}
    
    # 按名家汇总
    by_name = defaultdict(lambda: {'records': [], 'total_hits': 0, 'total_tests': 0})
    for rec in mingjia_data:
        by_name[rec['name']]['records'].append(rec)
        by_name[rec['name']]['total_tests'] += 1
    
    results = {}
    for name, info in by_name.items():
        records = info['records']
        # 计算每期命中率
        hit_counts = [r['hit_count'] for r in records if r['hit_count'] is not None]
        
        # 近10期 vs 前10期趋势
        recent_hits = hit_counts[:10] if len(hit_counts) >= 10 else hit_counts
        older_hits = hit_counts[10:20] if len(hit_counts) >= 20 else hit_counts[10:len(hit_counts)//2] if hit_counts else []
        
        avg_recent = sum(recent_hits) / len(recent_hits) if recent_hits else 0
        avg_older = sum(older_hits) / len(older_hits) if older_hits else avg_recent
        
        if avg_older > 0:
            trend = 'rising' if avg_recent > avg_older * 1.2 else ('falling' if avg_recent < avg_older * 0.8 else 'stable')
        else:
            trend = 'unknown'
        
        results[name] = {
            'total_tests': info['total_tests'],
            'avg_hits': round(avg_recent, 2),
            'trend': trend,
            'recent_records': len(recent_hits),
            'baseline': 2.0,  # 随机基准
            'vs_baseline': round(avg_recent - 2.0, 2),
        }
    
    return results


# ============ 可视化数据 ============

def heatmap_data(data: List, n_periods: int = 20) -> List[Dict]:
    """热力图: 每期每个号是否出现"""
    recent = data[:n_periods]
    return [
        {
            'expect': expect,
            'numbers': sorted(balls),
            'row': [1 if n in balls else 0 for n in range(1, 81)],
        }
        for expect, balls in recent
    ]

def miss_trend_data(data: List, n_periods: int = 50) -> List[Dict]:
    """遗漏走势图"""
    result = []
    for offset in range(min(n_periods, len(data))):
        window_data = data[offset:]
        misses = calc_misses(window_data)
        result.append({
            'offset': offset,
            'expect': data[offset][0],
            'misses': misses,
        })
    return result

def zone_heatmap(data: List, n_periods: int = 20) -> Dict:
    """区间热力图"""
    zones = [('01-20', 1, 20), ('21-40', 21, 40), ('41-60', 41, 60), ('61-80', 61, 80)]
    rows = []
    for expect, balls in data[:n_periods]:
        row = {}
        for zname, zs, ze in zones:
            row[zname] = sorted([b for b in balls if zs <= b <= ze])
        row['expect'] = expect
        row['sum'] = sum(balls)
        row['odd_count'] = sum(1 for b in balls if b % 2 == 1)
        rows.append(row)
    return {'rows': rows, 'zones': [z[0] for z in zones]}


# ============ 便捷入口 ============

if __name__ == '__main__':
    data = get_data(100)
    all_data = get_all_data()
    
    print(f"最新期: {data[0][0]}")
    print(f"数据量: {len(data)}期")
    
    rec = K8Recommender(data, all_data)
    analysis = rec.full_analysis()
    
    print(f"\n上期: {analysis['last_numbers']}")
    print(f"重号规律: 均值{analysis['repeat_mean']:.1f}个, 4-6个占{analysis['repeat_4to6_pct']:.0f}%")
    print(f"和值: 均值{analysis['sum_stats']['mean']:.0f}, 范围[{analysis['sum_stats']['p10']},{analysis['sum_stats']['p90']}]")
    print(f"奇偶: 均值{analysis['odd_stats']['mean']:.1f}")
    
    print("\n--- 策略对比 ---")
    for name, strat_fn in [
        ('纯随机', lambda r, n: r.strategy_random(n)),
        ('约束随机', lambda r, n: r.strategy_constrained_random(n)),
        ('重号策略', lambda r, n: r.strategy_repeat(n)),
        ('均衡配置', lambda r, n: r.strategy_balanced(n)),
    ]:
        bt = rec.backtest(strat_fn, 8, 50)
        print(f"  {name}: 均命中 {bt.get('avg_hits', 'N/A')}/8 ({bt.get('vs_random', 'N/A')})")
    
    print("\n--- 过滤约束 ---")
    f = K8Filter(data)
    f.set_constraints()
    print(f"  和值: [{f.min_sum}, {f.max_sum}]")
    print(f"  奇偶: [{f.min_odd}, {f.max_odd}]")
