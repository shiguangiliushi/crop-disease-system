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

class IntentAndCrossCropTests(TestCase):
    """第 591 批：多意图 + 跨作物降权

    这两条都直接影响"问番茄答土豆"这类可见错误，所以行为钉在测试里：
    以后改打分权重，若把跨作物条目又顶回前面，这里会红。
    """

    def setUp(self):
        from api.models import PestInfo

        PestInfo.objects.create(
            name='番茄晚疫病', crop_type='番茄', english_identifier='tomato_late_blight',
            symptoms='叶片出现水渍状暗绿斑，背面有白色霉层',
            description='晚疫病是卵菌病害，低温高湿易发。',
        )
        PestInfo.objects.create(
            name='马铃薯晚疫病', crop_type='马铃薯', english_identifier='potato_late_blight',
            symptoms='叶片出现水渍状暗绿斑，背面有白色霉层',
            description='晚疫病是卵菌病害，低温高湿易发。',
        )

    def test_detect_intents_returns_all_matches(self):
        from api.assistant.retriever import detect_intents

        intents = detect_intents('晚疫病用什么药、怎么预防')
        self.assertIn('chemical', intents)
        self.assertIn('prevention', intents)

    def test_detect_intents_falls_back_to_general(self):
        from api.assistant.retriever import detect_intents

        self.assertEqual(detect_intents('你好'), ['general'])
        self.assertEqual(detect_intents(''), ['general'])

    def test_detect_intent_keeps_first_for_compat(self):
        from api.assistant.retriever import detect_intent, detect_intents

        question = '晚疫病用什么药、怎么预防'
        self.assertEqual(detect_intent(question), detect_intents(question)[0])

    def test_cross_crop_entry_ranks_lower(self):
        from api.assistant.retriever import search

        hits = search('番茄晚疫病用什么药')
        identifiers = [h.pest.english_identifier for h in hits]
        self.assertIn('tomato_late_blight', identifiers)
        if 'potato_late_blight' in identifiers:
            self.assertLess(
                identifiers.index('tomato_late_blight'),
                identifiers.index('potato_late_blight'),
                '问番茄时，马铃薯晚疫病不得排在番茄晚疫病前面',
            )

    def test_anchor_is_not_penalized(self):
        """识别锚点即使是"别的作物"也必须置顶 —— 那是模型刚判定的结果。"""
        from api.assistant.retriever import search

        hits = search('这个病用什么药', pest_identifier='potato_late_blight')
        self.assertTrue(hits)
        self.assertEqual(hits[0].pest.english_identifier, 'potato_late_blight')

    def test_multi_intent_prompt_contains_both_focuses(self):
        from api.assistant import prompts

        messages = prompts.build_messages(
            '晚疫病用什么药、怎么预防', '<knowledge/>', ['chemical', 'prevention'], 'zh',
        )
        user_message = messages[-1]['content']
        self.assertIn('稀释倍数', user_message)   # chemical 侧重
        self.assertIn('预防', user_message)       # prevention 侧重

    def test_evaluate_flags_forbidden_entry(self):
        """forbid 命中要判失败 —— 否则"问番茄答土豆"在评测里看不出来。"""
        case = next(c for c in eval_set.EVAL_CASES if c.forbid)
        result = eval_set.evaluate(_search_returning(case.forbid[0]))
        row = next(r for r in result['cases'] if r['question'] == case.question)
        self.assertTrue(row['violated'])
        self.assertIn(row['question'], {r['question'] for r in eval_set.failures(result)})

class CropOnlyQueryTests(TestCase):
    """作物级提问（第 592 批）：`🌽呢` / `番茄呢` 这类只报了作物的问法。

    之前靠滑窗随便撞到一条词条，答出来像"随口挑了一条"；
    现在应当返回**该作物的全部词条**（按站内识别热度排序），
    让模型能回答"这个作物有哪些常见病害"。
    """

    def setUp(self):
        from api.models import PestInfo

        for identifier, name, crop in [
            ('corn_common_rust', '玉米普通锈病', '玉米'),
            ('corn_northern_leaf_blight', '玉米北方叶枯病', '玉米'),
            ('tomato_late_blight', '番茄晚疫病', '番茄'),
        ]:
            PestInfo.objects.create(
                name=name, crop_type=crop, english_identifier=identifier,
                symptoms='叶片有斑点', description='常见病害',
            )

    def test_detect_crop_only_questions(self):
        from api.assistant.retriever import is_crop_only

        self.assertEqual(is_crop_only('🌽呢'), ['玉米'])
        self.assertEqual(is_crop_only('玉米呢'), ['玉米'])
        self.assertEqual(is_crop_only('玉米有哪些病害'), ['玉米'])
        # 带了病害名就不是作物级提问 —— 这个边界最容易写错
        self.assertEqual(is_crop_only('玉米锈病'), [])
        self.assertEqual(is_crop_only('番茄叶子长白毛'), [])

    def test_crop_only_returns_all_entries_of_that_crop(self):
        from api.assistant.retriever import search

        hits = search('🌽呢', top_k=8)
        crops = {h.pest.crop_type for h in hits}
        self.assertEqual(crops, {'玉米'}, '作物级提问只能返回该作物的词条')
        identifiers = {h.pest.english_identifier for h in hits}
        self.assertEqual(identifiers, {'corn_common_rust', 'corn_northern_leaf_blight'})

    def test_crop_only_respects_top_k(self):
        from api.assistant.retriever import search

        self.assertEqual(len(search('🌽呢', top_k=1)), 1)

    def test_crop_only_explains_why(self):
        from api.assistant.retriever import search

        hits = search('玉米呢', top_k=2)
        self.assertTrue(hits)
        self.assertIn('作物级提问', hits[0].why)

class HealthyEntryPenaltyTests(TestCase):
    """报症状时健康词条不得排第一（第 599 批）。

    实测回归：重放校准版语料后，「马铃薯叶子有褐色斑点还有轮纹」把
    「健康马铃薯」排到了第 1 —— 因为健康词条正文里全是"叶片、生长、无病斑"，
    很容易被症状词蹭到分。
    """

    def setUp(self):
        from api.models import PestInfo

        PestInfo.objects.create(
            name='健康马铃薯', crop_type='马铃薯', english_identifier='potato_healthy',
            symptoms='叶片绿色，生长健壮。块茎发育正常，无病斑。',
            description='健康的马铃薯植株，未受病害侵染。',
        )
        PestInfo.objects.create(
            name='马铃薯早疫病', crop_type='马铃薯', english_identifier='potato_early_blight',
            symptoms='叶片出现褐色斑点，具同心轮纹，下部老叶先发病。',
            description='早疫病在高温高湿下流行。',
        )

    def test_symptom_question_does_not_rank_healthy_first(self):
        from api.assistant.retriever import search

        hits = search('马铃薯叶子有褐色斑点还有轮纹', top_k=3)
        self.assertTrue(hits)
        self.assertFalse(
            hits[0].pest.english_identifier.endswith('_healthy'),
            '报症状的提问不该把健康词条排到第一',
        )

    def test_care_question_still_allows_healthy(self):
        """问"怎么栽培"时健康词条仍可排前 —— 降权只针对症状类提问。"""
        from api.assistant.retriever import search

        hits = search('健康马铃薯怎么栽培', top_k=3)
        self.assertTrue(hits)
        self.assertTrue(hits[0].pest.english_identifier.endswith('_healthy'))
