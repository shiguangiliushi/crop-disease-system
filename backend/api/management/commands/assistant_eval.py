"""`assistant_eval` —— 助手检索的离线评测（第 590 批）

跑一遍固定问题集（`api/assistant/eval_set.py`），只调**检索**、不调大模型（不花钱）：

    python manage.py assistant_eval                 # 打表 + 汇总
    python manage.py assistant_eval --json          # 输出 JSON（接 CI / 存 baseline）
    python manage.py assistant_eval --strict        # 低于阈值退出码 1
    python manage.py assistant_eval --only-misses   # 只看没达标的用例

## 为什么不是 pytest

评测集要能**带真实语料**跑（38 条词条在库里），pytest 用的是构造数据，
量出来的命中率不代表线上。单元测试（`api/tests_assistant_eval.py`）只验算分逻辑，
真实命中率用这个命令在目标环境跑。

## 阈值

`MIN_TOP1_RATE` / `MIN_TOP3_RATE` / `MAX_NO_HIT_RATE` 写在 `eval_set` 里，
不放在命令行参数上 —— 否则"这次调低一点让它过"就成了常态。
"""
from __future__ import annotations

import json

from django.core.management.base import BaseCommand

from api.assistant import retriever
from api.assistant.eval_set import (
    MAX_NO_HIT_RATE,
    MIN_TOP1_RATE,
    MIN_TOP3_RATE,
    evaluate,
    failures,
)


class Command(BaseCommand):
    help = '助手检索离线评测（不调用大模型）'

    def add_arguments(self, parser):
        parser.add_argument('--json', action='store_true', help='输出 JSON')
        parser.add_argument('--strict', action='store_true', help='低于阈值退出码 1')
        parser.add_argument('--only-misses', action='store_true', help='只打印没达标的用例')

    def handle(self, *args, **options):
        result = evaluate(retriever.search)
        summary = result['summary']
        bad = failures(result)

        if options['json']:
            self.stdout.write(json.dumps({**result, 'failures': bad}, ensure_ascii=False, indent=2))
        else:
            self._print_table(result, only_misses=options['only_misses'])
            self.stdout.write('')
            self.stdout.write(
                f"用例 {summary['total']} · "
                f"top1 {summary['top1']}（{summary['top1_rate']:.0%}）· "
                f"top3 {summary['top3']}（{summary['top3_rate']:.0%}）· "
                f"无召回 {summary['none']} · 答错条目 {summary['miss']}"
            )

            if bad:
                self.stdout.write('')
                self.stdout.write(f'没达到用例要求 {len(bad)} 条：')
                for row in bad:
                    need = row['min_level']
                    self.stdout.write(
                        f"  · [{need}] {row['question']}  →  期望 {row['expect']} / 实际 {row['got']}"
                    )

        if options['strict']:
            problems = []
            if summary['top1_rate'] < MIN_TOP1_RATE:
                problems.append(f"top1 命中率 {summary['top1_rate']:.0%} < {MIN_TOP1_RATE:.0%}")
            if summary['top3_rate'] < MIN_TOP3_RATE:
                problems.append(f"top3 命中率 {summary['top3_rate']:.0%} < {MIN_TOP3_RATE:.0%}")
            if summary['no_hit_rate'] > MAX_NO_HIT_RATE:
                problems.append(f"无召回率 {summary['no_hit_rate']:.0%} > {MAX_NO_HIT_RATE:.0%}")
            if problems:
                self.stderr.write('✗ 评测未达标：' + '；'.join(problems))
                raise SystemExit(1)
            if bad:
                self.stderr.write(f'✗ 有 {len(bad)} 条用例没达到各自要求')
                raise SystemExit(1)

    def _print_table(self, result, *, only_misses: bool = False):
        self.stdout.write(f"{'结果':<6}{'问题':<34}{'期望':<28}{'实际 top-1'}")
        self.stdout.write('-' * 96)
        for row, case_ok in _paired(result):
            level = row['level']
            if only_misses and case_ok:
                continue
            mark = {'top1': '✓', 'top3': '~', 'miss': '✗', 'none': '∅'}[level]
            expect = ','.join(row['expect'])[:26]
            got = (row['got'][0] if row['got'] else '—')[:30]
            question = row['question'][:32]
            self.stdout.write(f'{mark:<6}{question:<34}{expect:<28}{got}')


def _paired(result):
    """把结果行与"该行是否达到用例要求"配对。

    ⚠️ `failures()` 返回的是**新 dict**（`{**row, 'min_level': ...}`），
    所以不能拿 `id(row)` 比对 —— 永远不相等。按问题文本配对，
    评测集里问题不重复（重复就说明用例写重了）。
    """
    bad_questions = {row['question'] for row in failures(result)}
    for row in result['cases']:
        yield row, row['question'] not in bad_questions
