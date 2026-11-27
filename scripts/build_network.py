import argparse
import csv
import platform
import unicodedata
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

import networkx as nx

FIELDS = (
    'record_id work_title work_title_en content_type genre producer target_country '
    'target_city city_source region channel platform dub_language cooperation_mode '
    'year date_detail source_url source_type confidence note'
).split()
WEIGHTS = ('count', 'frac', 'sal')


def normalize(value):
    return unicodedata.normalize('NFKC', value or '').strip()


def read_csv(path, required):
    with path.open(encoding='utf-8-sig', newline='') as file:
        reader = csv.DictReader(file)
        if not reader.fieldnames or not set(required) <= set(reader.fieldnames):
            raise ValueError(f'{path} 缺少必需字段：{", ".join(sorted(set(required) - set(reader.fieldnames or [])))}')
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f'{path} 第 {reader.line_num} 行字段数不正确')
            yield {key: normalize(value) for key, value in row.items()}


def project(args):
    countries = {}
    for row in read_csv(args.countries, ('alias', 'country')):
        alias, country = row['alias'], row['country']
        if not alias or not country or (alias in countries and countries[alias] != country):
            raise ValueError(f'国家名单存在空值或冲突：{alias}')
        countries[alias] = country

    salience = {}
    if args.weights:
        for row in read_csv(args.weights, ('work_title', 'salience')):
            title, weight = row['work_title'], float(row['salience'])
            if not title or title in salience or not 1 <= weight <= 5:
                raise ValueError(f'显著度须为 1–5，且每个作品只填一次：{title}')
            salience[title] = weight

    nodes, works, counts = set(), defaultdict(set), Counter()
    for row in read_csv(args.input, FIELDS):
        counts['读入'] += 1
        title, raw_country = row['work_title'], row['target_country']
        try:
            year = int(row['year'])
        except ValueError:
            counts['年份缺失或无效'] += 1
            continue
        if not args.year_min <= year <= args.year_max:
            counts['年份越界'] += 1
        elif raw_country.upper().startswith('RG:'):
            counts['区域记录'] += 1
        elif not title or not row['channel'] or row['channel'] == '待核':
            counts['作品或渠道待核'] += 1
        elif raw_country not in countries:
            counts['国家未入名单或未映射'] += 1
            print(f'国家未入名单或未映射：{raw_country or "空白"}')
        else:
            counts['入网'] += 1
            country = countries[raw_country]
            nodes.add(country)
            works[title, year].add(country)

    graph = nx.Graph()
    graph.add_nodes_from(sorted(nodes))
    missing_weights = set()
    for (title, _year), covered in sorted(works.items()):
        if len(covered) < 2:
            continue
        if title not in salience:
            missing_weights.add(title)
        fraction = 1 / (len(covered) - 1)
        for left, right in combinations(sorted(covered), 2):
            if not graph.has_edge(left, right):
                graph.add_edge(left, right, count=0, frac=0.0, sal=0.0)
            edge = graph[left][right]
            edge['count'] += 1
            edge['frac'] += fraction
            edge['sal'] += salience.get(title, 1.0) * fraction
    return graph, counts, missing_weights


def summarize(graph):
    components = sorted(nx.connected_components(graph), key=lambda c: (-len(c), tuple(sorted(c))))
    largest = graph.subgraph(components[0] if components else [])
    density = nx.density(graph)
    closeness = nx.closeness_centrality(largest)
    path = nx.average_shortest_path_length(largest) if largest else None
    clustering = nx.average_clustering(largest) if largest else None
    weights = {}
    for weight in WEIGHTS:
        if graph.number_of_edges():
            groups = nx.community.greedy_modularity_communities(graph, weight=weight)
            modularity = nx.community.modularity(graph, groups, weight=weight)
        else:
            groups, modularity = list(nx.connected_components(graph)), None
        weights[weight] = (density, nx.average_clustering(largest, weight=weight) if largest else None,
                           modularity, len(groups))
    return components, largest, closeness, path, clustering, weights


def write_csv(path, headers, rows):
    with path.open('w', encoding='utf-8-sig', newline='') as file:
        writer = csv.writer(file)
        writer.writerow(headers)
        writer.writerows(rows)


def pretty(value):
    return '不适用' if value is None else f'{value:.6f}'


def export(args, graph, counts, missing_weights):
    components, largest, closeness, path, clustering, weights = summarize(graph)
    n, m, size = len(graph), graph.number_of_edges(), len(largest)
    share = size / n if n else 0
    top = sorted(graph.degree(), key=lambda item: (-item[1], item[0]))
    third = top[min(2, len(top)-1)][1] if top else None
    leaders = [(country, degree) for country, degree in top if degree >= third] if top else []
    out = args.output
    out.mkdir(parents=True, exist_ok=True)
    write_csv(out/'nodes.csv', ['country', 'degree', 'in_largest_component', 'closeness'], (
        (country, degree, country in largest, closeness.get(country)) for country, degree in top
    ))
    write_csv(out/'edges.csv', ['source', 'target', 'count', 'frac', 'sal'], (
        (left, right, *(attrs[key] for key in WEIGHTS)) for left, right, attrs in graph.edges(data=True)
    ))
    nx.set_edge_attributes(graph, nx.get_edge_attributes(graph, "count"), "weight")
    nx.write_gexf(graph, out/'传播网络.gexf')
    lines = [
        '# 网络结构指标', '', '## 1. 输入与运行参数', '',
        f'- 输入 `{args.input}`，国家名单 `{args.countries}`。',
        f'- 年份 {args.year_min}–{args.year_max}，按作品名和年份分组，覆盖国家去重后两两配对。',
        f'- Python {platform.python_version()}，NetworkX {nx.__version__}。社区使用贪心模块度算法，分辨率 1。',
        f'- 显著度表 {str(args.weights) if args.weights else "未提供"}。缺显著度的出边作品 {len(missing_weights)} 部，按 1.0。',
        '- 记录统计 ' + '，'.join(f'{key} {value}' for key, value in counts.items()) + '。',
        '', '## 2. 结构指标', '',
        f'- 国家节点 N = {n}（含孤立点），无向边 M = {m}。',
        f'- 连通分量 {len(components)} 个，规模 {", ".join(str(len(c)) for c in components) or "无"}。',
        f'- 最大连通分量含 {size} 国，占全图 {share:.2%}。',
        f'- 全图密度 {pretty(nx.density(graph))}，公式为 2M / [N(N−1)]，N < 2 时记为 0。',
        f'- 最大分量内平均最短路径 {pretty(path)}（按无权跳数），平均聚类系数 {pretty(clustering)}。',
        '- 接近中心性只在最大分量内计算，为 (n−1) 除以到其余节点的距离之和；其余国家留空。',
        '- 度前三（含末位并列）' + '、'.join(f'{country} {degree}' for country, degree in leaders) + '。',
        '- 孤立国家 ' + ('、'.join(sorted(nx.isolates(graph))) or '无') + '。',
        '', '### 2.2 三套边权对照', '',
        '| 边权 | 密度（全图） | 加权聚类（最大分量） | 模块度 Q（全图） | 社区数（全图） |',
        '|---|---:|---:|---:|---:|',
    ]
    lines.extend(f'| {key} | {pretty(d)} | {pretty(c)} | {pretty(q)} | {groups} |'
                 for key, (d, c, q, groups) in weights.items())
    lines.extend([
        '', '- count 每个共同覆盖的作品组加 1。frac 每个作品组加 1/(k−1)。sal 加 s/(k−1)。',
        '- 三套边权共用节点和边，密度一致。加权聚类采用 NetworkX 的 Onnela 形式，在最大分量内以该分量最大边权归一化。',
        '- 模块度 Q 为各社区内部边权占比减去该社区加权度占比的平方，再对所有社区求和。',
        '', '### 3. 样例检查', '',
        f'- 三套边集一致：{"通过" if all(all(attrs[key] > 0 for key in WEIGHTS) for _, _, attrs in graph.edges(data=True)) else "未通过"}。',
        f'- 最大分量占比 ≥ 80%：{"通过" if components and share >= .8 else "未通过"}。',
        f'- 密度及边数范围：{"通过" if 0 < nx.density(graph) < 1 and m <= n*(n-1)/2 else "未通过"}。',
        f'- 平均路径范围 1 至 N−1：{"通过" if path is not None and 1 <= path <= n-1 else "未通过"}。',
        f'- 三套 Q 均在 (0,1) 且社区数至少 2：{"通过" if all(q is not None and 0 < q < 1 and groups >= 2 for _, _, q, groups in weights.values()) else "未通过"}。',
        '', '样例指标用于验算。本网络中的边描述共同发行落地。',
    ])
    (out/'网络结构指标.md').write_text('\n'.join(lines)+'\n', encoding='utf-8')
    print(f'N={n} M={m} density={nx.density(graph):.6f} components={len(components)} largest={size} ({share:.2%})')


def main():
    parser = argparse.ArgumentParser(description='按专项口径建立国家无向投影')
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--countries', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--weights', type=Path)
    parser.add_argument('--year-min', type=int, default=2013)
    parser.add_argument('--year-max', type=int, default=2025)
    args = parser.parse_args()
    if args.year_min > args.year_max:
        parser.error('年份下限不能大于上限')
    export(args, *project(args))


if __name__ == '__main__':
    main()
