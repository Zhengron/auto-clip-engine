"""
样片深度分析 — 提取剪辑模式、文字样式、转场类型

分析维度：
1. 片段结构（每个片段的时长、顺序）
2. 转场（类型、时长、位置）
3. 文字叠加（位置、样式、持续时间）
4. 画面构图（分辨率、裁切比例）
"""
import subprocess, json, os, sys, re
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

SAMPLES = {
    'type1': 'D:/ClaudeCode/material/样片/type_1_sample_01.mp4',
    'type2_v1': 'D:/ClaudeCode/material/样片/type_2_sample_01.mp4',
    'type2_v2': 'D:/ClaudeCode/material/样片/type_2_sample_02.mp4',
}

def run_ff(cmd, timeout=60):
    return subprocess.run(cmd, capture_output=True,
                          encoding='utf-8', errors='replace', timeout=timeout)

def analyze_structure(path):
    """分析视频的结构：片段时长、转场位置"""
    # 获取基础信息
    r = run_ff(['ffprobe', '-v', 'quiet', '-print_format', 'json',
                '-show_format', '-show_streams', path])
    d = json.loads(r.stdout)
    vs = next((s for s in d['streams'] if s['codec_type'] == 'video'), None)
    dur = float(d['format']['duration'])
    w, h = vs['width'], vs['height']
    fps_eval = eval(vs.get('r_frame_rate', '30/1'))

    # 场景检测（多个阈值）
    results = {}
    for threshold in [0.1, 0.2, 0.3, 0.4]:
        r2 = run_ff(['ffmpeg', '-i', path, '-vf',
                     f'select=gt(scene\\,{threshold}),showinfo',
                     '-f', 'null', '-', '-nostats'], timeout=30)
        scenes = []
        for line in r2.stderr.split('\n'):
            m = re.search(r'pts_time:([\d.]+)', line)
            if m:
                t = float(m.group(1))
                if t > 0.15:
                    scenes.append(round(t, 3))
        results[threshold] = scenes

    # 分析转场：相邻场景切换时间差 < 0.1s 的是硬切，> 0.1s 的可能是叠化
    transitions = []
    all_scenes = results[0.2]  # 用 0.2 阈值
    prev = 0
    for i, sc in enumerate(all_scenes):
        seg_dur = sc - prev
        if seg_dur < 0.15:
            # 可能是转场自身
            transitions.append({
                'position': round(prev, 2),
                'type': 'dissolve' if seg_dur > 0.03 else 'hard_cut',
                'duration': round(seg_dur, 2),
            })
        prev = sc

    # 最后一段
    final_seg = dur - prev
    if final_seg < 3.0:
        transitions.append({
            'position': round(prev, 2),
            'type': 'fade_out',
            'duration': round(final_seg, 2),
        })

    return {
        'resolution': f'{w}x{h}',
        'aspect': round(w/h, 4),
        'fps': round(fps_eval, 1),
        'duration': round(dur, 2),
        'scene_changes': results[0.2],
        'transitions': transitions,
        'segment_count': len(results[0.2]) + 1,
    }

def analyze_text_regions(path):
    """检测文字可能出现的区域和时机"""
    # 提取所有帧
    os.makedirs('temp/analysis', exist_ok=True)
    name = os.path.basename(path).replace('.mp4', '')

    # 用 signalstats 检测每帧的变化（文字出现时画面统计特征会变）
    r = run_ff(['ffmpeg', '-i', path,
                '-vf', 'signalstats=stat=brng,metadata=print',
                '-f', 'null', '-', '-nostats'],
               timeout=60)

    # 更实用的方法：用 OCR 预处理检测文字区域
    # 提取文字可能出现的关键帧（通过检测画面下半部分的亮度突变）
    r2 = run_ff(['ffmpeg', '-i', path,
                 '-vf', 'crop=iw:ih*0.3:0:ih*0.7,blackdetect=d=0.1:pix_th=0.1',
                 '-f', 'null', '-', '-nostats'],
                timeout=30)

    # 解析 blackdetect 输出找非黑帧（有文字的地方）
    text_times = []
    for line in r2.stderr.split('\n'):
        m = re.search(r'black_start:([\d.]+).*black_end:([\d.]+)', line)
        if m:
            # 黑场间隙 = 可能有文字
            pass  # 反向逻辑

    # 简化：基于场景分段推算文字出现的时间窗口
    return text_times

def analyze_all():
    """全面分析所有样片"""
    print("=" * 70)
    print("  样片深度分析")
    print("=" * 70)

    for label, path in SAMPLES.items():
        print(f"\n{'─'*50}")
        print(f"  {label}: {os.path.basename(path)}")
        print(f"{'─'*50}")

        struct = analyze_structure(path)
        print(f"  分辨率: {struct['resolution']} (宽高比 {struct['aspect']:.4f})")
        print(f"  帧率: {struct['fps']}fps  时长: {struct['duration']}s")
        print(f"  场景切换点 ({struct['segment_count']}段): {struct['scene_changes']}")

        if struct['transitions']:
            print(f"  转场分析:")
            for t in struct['transitions']:
                print(f"    @{t['position']}s: {t['type']} ({t['duration']}s)")

        # 计算每个片段的时长
        scenes = [0] + struct['scene_changes'] + [struct['duration']]
        segments = []
        for i in range(len(scenes)-1):
            d = scenes[i+1] - scenes[i]
            if d > 0.1:  # 过滤极短的转场
                segments.append(round(d, 2))
        print(f"  有效片段时长: {segments}")

    # 汇总对比
    print(f"\n{'='*70}")
    print("  两种类型对比")
    print(f"{'='*70}")

    t1 = analyze_structure(SAMPLES['type1'])
    t2_1 = analyze_structure(SAMPLES['type2_v1'])
    t2_2 = analyze_structure(SAMPLES['type2_v2'])

    print(f"""
  Type 1 (快节奏):
    分辨率: {t1['resolution']}  宽高比: {t1['aspect']:.4f}
    片段数: {t1['segment_count']}  平均段长: {t1['duration']/t1['segment_count']:.1f}s
    转场数: {len(t1['transitions'])}

  Type 2 (信任感):
    示例1: {t2_1['resolution']} {t2_1['segment_count']}段 {t2_1['duration']}s
    示例2: {t2_2['resolution']} {t2_2['segment_count']}段 {t2_2['duration']}s
    平均段长: {(t2_1['duration']/t2_1['segment_count'] + t2_2['duration']/t2_2['segment_count'])/2:.1f}s

  关键差异:
    - Type 1: 段短 ({t1['duration']/t1['segment_count']:.1f}s/段), 切得快
    - Type 2: 段长 ({(t2_1['duration']/t2_1['segment_count'] + t2_2['duration']/t2_2['segment_count'])/2:.1f}s/段), 偏叙事
    - 宽高比: {t1['aspect']:.4f} (接近 9:21, 很窄)
    - Type 2 有一个低分辨率版本 ({t2_1['resolution']})
""")

if __name__ == '__main__':
    analyze_all()
