"""助手检索评测的算分逻辑（第 590 批）

这里只测 `eval_set.evaluate()` 的**判定与汇总**，不跑真实检索：
真实命中率取决于库里的 38 条词条，属于"环境相关"的数字，
用 `manage.py assistant_eval` 在目标环境跑（见该命令的 docstring）。
"""
from django.test import TestCase

from api.assistant import eval_set


class _FakeHit:
    def __init__(self, identifier):
        self.pest = type('P', (), {'english_identifier': identifier})()


def _search_returning(*identifiers):
    """造一个"总是返回这些命中"的检索函数（不足 top_k 也无所谓）。"""
    def _search(question, *, pest_identifier=''):
        return [_FakeHit(i) for i in identifiers]
    return _search


class EvaluateTests(TestCase):
    def test_top1_when_first_identifier_matches(self):
        case = eval_set.EVAL_CASES[0]
        result = eval_set.evaluate(_search_returning(case.expect[0]))
        self.assertEqual(result['cases'][0]['level'], 'top1')

    def test_third_place_counts_as_top3(self):
        # 第一条不匹配、第三条匹配 → top3（不达标 top1 的要求，但也不算 miss）
        case = eval_set.EVAL_CASES[0]
        result = eval_set.evaluate(_search_returning('zzz_nothing', 'yyy_nothing', case.expect[0]), top_k=3)
        self.assertEqual(result['cases'][0]['level'], 'top3')

    def test_no_hits_is_none(self):
        result = eval_set.evaluate(_search_returning())
        self.assertEqual(result['cases'][0]['level'], 'none')
        self.assertEqual(result['summary']['none'], result['summary']['total'])
        self.assertEqual(result['summary']['no_hit_rate'], 1.0)

    def test_identifiers_are_normalized(self):
        """`tomato___late_blight` 与 `tomato_late_blight` 视为同一个词条。"""
        self.assertEqual(
            eval_set.norm_identifier('Tomato___Late_Blight'),
            eval_set.norm_identifier('tomato_late_blight'),
        )

    def test_summary_rates_add_up(self):
        result = eval_set.evaluate(_search_returning())
        summary = result['summary']
        self.assertEqual(summary['total'], len(eval_set.EVAL_CASES))
        self.assertEqual(summary['top1'] + summary['top3'] + summary['none'] + summary['miss'], summary['total'])

    def test_failures_respect_min_level(self):
        """全部无召回时，每一条用例都应算作"没达标"。"""
        result = eval_set.evaluate(_search_returning())
        self.assertEqual(len(eval_set.failures(result)), len(eval_set.EVAL_CASES))

    def test_case_count_is_locked(self):
        """用例数量写死一个下限：删用例来"提高命中率"会让这条测试红。"""
        self.assertGreaterEqual(len(eval_set.EVAL_CASES), 12)
