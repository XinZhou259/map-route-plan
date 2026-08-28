# -*- coding: utf-8 -*-
"""
命令行批量出图（页面之外的另一个入口，逻辑走同一套 docx_parser + trip_maps）。

    python generate_maps.py "行程.docx" --region Hawaii --start "Wyndham Kona" --end "Wyndham Kona"
"""
import argparse
import sys

import temp_setup

temp_setup.configure_temp_dir()

import core
import docx_parser
import itinerary as itin
import trip_maps


def main(argv=None):
    parser = argparse.ArgumentParser(description="根据行程文档批量生成每天的驾车路线图")
    parser.add_argument("document", help="行程文档路径（.docx / .txt / .md）")
    parser.add_argument("-o", "--out-dir", default="output", help="图片输出目录（默认 output）")
    parser.add_argument("--region", default="", help="地区提示，拼在每个地点后面参与搜索，例如 Hawaii")
    parser.add_argument("--start", default="", help="每天默认起点（例如酒店），当天首个地点不是它时自动补上")
    parser.add_argument("--end", default="", help="每天默认终点，同 --start")
    parser.add_argument("--optimize", action="store_true",
                        help="固定每天首尾、重排中间点（默认按文档原顺序）")
    args = parser.parse_args(argv)

    parsed = docx_parser.parse_document(args.document)
    if not parsed.days:
        print("没有从文档里解析出任何一天的行程，请检查文档里是否有 `Day 1` / `第1天` 这样的标题。")
        return 1

    final = itin.apply_defaults(parsed, start=args.start, end=args.end, region_hint=args.region)
    print(f"解析出 {len(final.days)} 天行程：")
    for day in final.days:
        print(f"  {day.label}: {len(day.stops)} 个地点")

    def on_progress(done, total, label):
        print(f"\n[{done}/{total}] {label}")

    results = trip_maps.generate_day_maps(final, args.out_dir, optimize=args.optimize,
                                          progress_cb=on_progress)
    for r in results:
        if r.ok:
            print(f"  已保存 {r.image_path}  "
                  f"{core.format_distance(r.distance_m)} / {core.format_duration(r.duration_s)}")
        else:
            print(f"  失败：{r.error}")

    summary = trip_maps.summarize(results)
    print(f"\n完成 {summary['ok']}/{summary['days']} 天，"
          f"总距离 {core.format_distance(summary['total_distance_m'])}，"
          f"总时长 {core.format_duration(summary['total_duration_s'])}")
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
