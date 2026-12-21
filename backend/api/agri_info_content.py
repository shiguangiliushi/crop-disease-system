"""
第 641 批：农技资讯（原行业动态）的自有内容种子 + 数据订正（可重复执行）
============================================================================

## 为什么要有这个文件

第 640 批把 3 篇自有农技资讯（28/29/30）直接写进了生产库；但：
- 这些正文只存在于生产 DB，仓库里没有迁移/种子 —— 换库、演示环境重建、重新部署会回到旧状态；
- 2026-12-21 01:51 左右线上出现状态互换：旧文章 20/22/27 又被发布，28/29/30 变成草稿
  （前台只看到 3 篇外部来源内容）—— 说明仅靠一次性脚本/人工操作不可靠。

这里把「下架外部来源 + 恢复/发布 3 篇自有内容」收口为**同一份数据 + 一个幂等函数**：
- Django 数据迁移 `0096_agri_info_640` 在 migrate 时执行一次（新库/重建/恢复备份时自动落地）；
- 管理命令 `python manage.py settle_agri_info [--dry-run]` 可随时重复核对/订正；
- **不触发订阅通知**：只走 ORM update/save，不调用 `notify_news_subscribers()`；
- 不删除任何旧记录：外部来源旧文只下架、保留后台草稿。

## 口径

- 公开的农技资讯只允许：`source == '本站编辑整理'` 且 `category in ('tech', 'notice')`；
- 旧的外部来源文章（`LEGACY_EXTERNAL_IDS`）以及任何不满足上面口径的已发布记录 → 下架（保留草稿）；
- 3 篇自有文章按标题 upsert（沿用已有 id；不存在才新建），内容/摘要/标签/关联病害一并校正；
- 幂等：重复执行不新增重复记录、不改变已发布集合（除非有人又把状态改坏）。
"""

AGRI_SOURCE = '本站编辑整理'
AGRI_SOURCE_EN = 'Edited by this site'
PUBLIC_NEWS_CATEGORIES = ('tech', 'notice')
#: 第 640 批之前已存在的外部来源旧文（12/16/17/20/21/22/25/27）；只下架，不删除
LEGACY_EXTERNAL_IDS = (12, 16, 17, 20, 21, 22, 25, 27)

#: 3 篇自有内容（与生产 id 28/29/30 对应；按 title upsert）
AGRI_INFO_ARTICLES = [
    {'title': '「农技资讯」栏目说明', 'title_en': 'About Agri Info', 'summary': '本栏目只发布本站编辑整理、复核的自有农技与平台内容，不转载外部新闻。', 'content': '<h2>我们发什么</h2>\n<p>「农技资讯」发布三类内容：<strong>农技科普</strong>（种植与病虫害防治要点）、<strong>平台公告</strong>（功能更新、使用说明）以及编辑整理复核过的农事参考。内容尽量写明依据；涉及用药时提醒以当地植保部门指导和农药标签为准。</p>\n<h2>我们不做什么</h2>\n<ul>\n<li>不转载外部新闻，不发布时政、行情类资讯报道；</li>\n<li>此前发布的外部来源文章已全部下架，并保留在后台草稿中；历史数据未删除，但不再对外展示；</li>\n<li>不把资讯内容当作诊断结论或用药处方。</li>\n</ul>\n<h2>如何核对与反馈</h2>\n<p>看到不熟悉的病害，可以在「病害识别」拍照或查「病害百科」；拿不准时到「问助手」追问，或把结果复制求助发给当地农技人员。发现资讯错漏，请通过「意见反馈」告诉我们，编辑会核对后修正。</p>\n<p><em>本站编辑整理；本栏目内容仅供参考，不替代当地植保部门指导。</em></p>', 'content_en': '<h2>What we publish</h2>\n<p>Agri Info carries in-house <strong>agronomy explainers</strong> (growing and pest-management essentials), <strong>platform notices</strong> (feature updates and how-to guides) and editor-reviewed field notes. Sources and caveats are stated where relevant; for pesticide use, follow local plant-protection advice and the product label.</p>\n<h2>What we do not do</h2>\n<ul>\n<li>We do not repost external news or publish current-affairs or market reports;</li>\n<li>Previously published external-source articles have all been unpublished and kept as drafts in the admin; no historical data was deleted, but they are no longer shown publicly;</li>\n<li>Agri Info is not a diagnosis or a prescription.</li>\n</ul>\n<h2>Check and give feedback</h2>\n<p>For an unfamiliar disease, run a photo diagnosis or browse the disease wiki; ask the assistant when unsure, or copy a help request to a local adviser. Report errors via Feedback and an editor will verify and correct them.</p>\n<p><em>Edited by this site. For reference only — it does not replace local plant-protection advice.</em></p>', 'category': 'notice', 'tags': '平台公告,农技资讯,内容说明', 'is_featured': False, 'related_pest': None},
    {'title': '手机拍照识别与补拍指南：田间怎么拍更准', 'title_en': 'Phone photo tips: how to shoot and re-shoot in the field', 'summary': '拍清楚、看懂结果、必要时补拍或问助手：把手机端识别用顺手的几个要点。', 'content': '<h2>拍之前：让叶片占满画面</h2>\n<ul>\n<li>叶片占满画面，病斑清晰可见；不要让太多背景或土块抢镜。</li>\n<li>顺光拍摄，避开阴影与反光；对焦在病斑上。</li>\n<li>识别通常只需 1～3 秒，保持网络畅通；弱网时图片会先保存在手机里。</li>\n</ul>\n<h2>结果把握不大？按这三张补拍</h2>\n<p>结果页给出的把握低于 40% 时，会显示「补拍近景 / 拍摄叶背 / 拍摄整株」三个入口，并给出对应拍摄提示：</p>\n<ul>\n<li><strong>补拍近景</strong>：把镜头靠近病斑，拍清楚边缘和颜色；</li>\n<li><strong>拍摄叶背</strong>：把叶片翻过来，拍叶背的病斑和霉层；</li>\n<li><strong>拍摄整株</strong>：退后一点，把整株或整片叶拍全，便于判断发病位置。</li>\n</ul>\n<h2>看懂置信度，再决定下一步</h2>\n<ul>\n<li><strong>把握较大（≥70%）</strong>：可先按结果页的防治建议处理，并结合田间实际；</li>\n<li><strong>把握一般（40～69%）</strong>：结合病斑形态和叶背再判断，不确定可补拍或问助手；</li>\n<li><strong>把握不大（&lt;40%）</strong>：先补拍再识别，不要只凭这一次结果用药。</li>\n</ul>\n<p>结果页底部固定有「再拍一张 / 问助手 / 复制求助 / 纠错」：问助手可以直接点「怎么防治？、用什么药？、多久用一次？、会传染吗？、需要补拍吗？」快捷问题；纠错时可以选「正确病害是哪一种」，帮助模型改得更准。</p>\n<h2>弱网也能先拍后传</h2>\n<p>断网或识别请求失败时，照片会先存到「待同步照片」。回到有信号的地方后打开识别页会自动补传；也可以在「我的」查看还有几张待同步。补传成功后才会进入识别记录。</p>\n<h2>提醒</h2>\n<p>识别结果仅供参考，发现检疫性病害请联系当地植保站；用药请按农药标签和当地植保部门指导。更多说明可在「帮助中心」查看。</p>', 'content_en': '<h2>Before shooting: fill the frame with the leaf</h2>\n<ul>\n<li>Keep the leaf large in the frame and the lesions sharp; avoid background clutter.</li>\n<li>Shoot with the light behind you; avoid shadows and glare; focus on the lesion.</li>\n<li>Detection usually takes 1–3 seconds; keep a stable connection. On poor networks the photo is saved on your phone first.</li>\n</ul>\n<h2>Low confidence? Re-shoot in three ways</h2>\n<p>When confidence is below 40%, the result page offers “Close-up / Leaf underside / Whole plant” buttons with matching shooting tips:</p>\n<ul>\n<li><strong>Close-up</strong>: move closer to the lesion and capture its edge and colour clearly;</li>\n<li><strong>Leaf underside</strong>: turn the leaf over and capture lesions and mould on the underside;</li>\n<li><strong>Whole plant</strong>: step back and capture the whole plant or leaf to show where symptoms occur.</li>\n</ul>\n<h2>Read the confidence before acting</h2>\n<ul>\n<li><strong>High (≥70%)</strong>: follow the treatment advice, while checking against field signs;</li>\n<li><strong>Medium (40–69%)</strong>: compare lesions and the leaf underside; re-shoot or ask the assistant if unsure;</li>\n<li><strong>Low (&lt;40%)</strong>: re-shoot before detecting again, and do not treat based on this single result.</li>\n</ul>\n<p>The bottom bar on the result page keeps four actions: “Take another / Ask assistant / Copy help request / Fix result”. Quick questions cover treatment, product choice, interval, spread and whether to re-shoot. “Fix result” lets you pick the correct disease, which helps improve the model.</p>\n<h2>Shoot now, upload later on poor networks</h2>\n<p>When offline or when the request fails, the photo is saved under “Photos to sync”. Open the Detect page once you have signal to upload automatically, and check the count on the Me tab. A record is created only after the upload succeeds.</p>\n<h2>Reminder</h2>\n<p>Results are for reference only. Report quarantine diseases to your local plant-protection station; follow pesticide labels and local advice. See Help for more.</p>', 'category': 'tech', 'tags': '拍照识别,补拍,使用指南', 'is_featured': False, 'related_pest': None},
    {'title': '苹果黑腐病冬季清园与生长季防治要点', 'title_en': 'Apple black rot: winter orchard sanitation and in-season management', 'summary': '苹果黑腐病可致果实黑腐、叶片蛙眼斑和枝干溃疡。抓住冬季清园与生长季保护两个窗口，压低越冬菌源。', 'content': '<h2>为什么冬季清园是重点</h2>\n<p>苹果黑腐病由真菌引起。病菌在枝干溃疡斑、树上僵果、死枝（尤其是火疫病后枯死的枝梢）及剪锯口残桩上越冬；翌春遇雨释放孢子，借风雨反溅和昆虫传播，从皮孔、气孔、叶痕、剪锯口、冻伤或虫伤侵入。高温高湿（适温 25～28 ℃、叶面结露）时侵染快，果实近成熟期遇雨发病重。</p>\n<h2>先认准三种症状</h2>\n<ul>\n<li><strong>果实黑腐</strong>：果面（多在萼端）出现褐色腐烂斑，病部果肉褐色但保持僵硬；稍大病斑可见同心轮纹，后期散生黑色小粒点。病果干缩成黑色僵果，常挂在树上越冬。</li>\n<li><strong>叶片蛙眼斑</strong>：叶面初生紫色小斑点，后扩大为近圆形病斑（约 4～8 mm），边缘紫红至红褐色、中央浅褐至黄褐色，形似蛙眼。</li>\n<li><strong>枝干溃疡</strong>：枝杈、主干等部位出现凹陷的红褐色溃疡斑，树皮粗糙开裂，病健交界明显。</li>\n</ul>\n<h2>冬季与早春：清园减菌源</h2>\n<ul>\n<li>休眠期（2～3 月严寒时）结合修剪，彻底剪除病僵果、死枝、溃疡枝、火疫病枯死枝及残桩，集中烧毁或深埋。</li>\n<li>秋冬摘除树上僵果、剪除病枯枝并移出果园处理；枝干病疤在春季刮治后涂药保护。</li>\n<li>避免在树体上遗留死桩，锯口涂保护剂；避免在雨天修剪造成新伤口。</li>\n<li>加强肥水管理，增强树势，防止干旱与积涝；同时防治火疫病、腐烂病等其他病害，减少死枝和伤口。</li>\n</ul>\n<h2>生长季：保护与监测</h2>\n<ul>\n<li>生长期以保护性措施为主，结合果园卫生、合理修剪与肥水管理；行间生草可改善小气候、减少雨水反溅。</li>\n<li><strong>监测</strong>：生长季定期巡查枝干溃疡斑和树上僵果；近成熟期（采收前 4～6 周）每周调查一次果实病果率，雨后重点查病情发展。</li>\n<li>果实套袋、避免机械伤、成熟时适时采收，可减少果实受害与伤口。</li>\n</ul>\n<h2>关于用药</h2>\n<p>休眠期可选用石硫合剂等铲除枝干菌源，生长期以保护性杀菌剂为主，发病初期或雨后按标签选用登记药剂。<strong>具体药剂、浓度、次数与安全间隔期，请以当地植保部门指导和农药标签为准</strong>；不要仅凭本条资讯自行加大剂量或混配。</p>\n<h2>发现相似症状怎么办</h2>\n<p>田间症状受品种、生育期和天气影响，可能与其它病害相似。可在本系统拍照识别或查阅病害百科对照；拿不准时联系当地植保站复核。识别结果与本文仅供参考，不替代专业诊断。</p>\n<p><em>内容整理自本站「苹果黑腐病」病害百科词条（编辑复核）；如发现错漏，欢迎通过意见反馈指出。</em></p>', 'content_en': '<h2>Why winter sanitation matters</h2>\n<p>Apple black rot is a fungal disease. The pathogen overwinters in branch cankers, mummified fruit left on trees, dead twigs and pruning stubs. In spring, rain releases spores that spread by rain splash and insects, entering through lenticels, stomata, leaf scars, pruning cuts, frost damage or insect wounds. Infection is rapid under warm, humid conditions (about 25–28 °C with dew) and fruit is most at risk when rain falls near maturity.</p>\n<h2>Recognise the three main symptoms</h2>\n<ul>\n<li><strong>Fruit black rot</strong>: a brown rot patch, usually near the calyx end; the flesh stays firm at first, later showing concentric rings and small black dots. Affected fruit shrinks into a black mummy and often stays on the tree over winter.</li>\n<li><strong>Frogeye leaf spot</strong>: small purple spots that enlarge into round 4–8 mm lesions with a reddish-purple margin and a pale brown centre.</li>\n<li><strong>Branch canker</strong>: sunken reddish-brown cankers on limbs and trunks, with rough, cracked bark and a clear margin between healthy and diseased tissue.</li>\n</ul>\n<h2>Dormant season: reduce the inoculum</h2>\n<ul>\n<li>During dormant pruning (severe cold in February–March), remove mummified fruit, dead twigs, cankered branches and fire-blight-killed wood; burn or bury them away from the orchard.</li>\n<li>Pick off mummified fruit and prune dead or cankered wood in autumn/winter; scrape old cankers in spring and protect the wound.</li>\n<li>Avoid leaving dead stubs; paint pruning wounds with a protectant; do not prune in wet weather.</li>\n<li>Balance fertiliser and water, avoid drought and waterlogging, and manage fire blight and other canker diseases to reduce dead wood and wounds.</li>\n</ul>\n<h2>Growing season: protect and monitor</h2>\n<ul>\n<li>Use orchard sanitation, sensible pruning and balanced nutrition; a grass cover between rows can improve the microclimate and reduce rain splash.</li>\n<li><strong>Monitor</strong>: inspect cankers and mummified fruit regularly; in the last 4–6 weeks before harvest, check fruit disease weekly, especially after rain.</li>\n<li>Fruit bagging, avoiding mechanical injury and timely harvest reduce fruit damage and wounds.</li>\n</ul>\n<h2>About chemical control</h2>\n<p>Lime sulphur or similar products can be used in the dormant season to reduce overwintering inoculum, with protectant fungicides during the growing season. <strong>Product choice, rate, number of applications and pre-harvest interval must follow local plant-protection advice and the product label.</strong></p>\n<h2>Not sure which disease it is?</h2>\n<p>Use the in-app photo diagnosis or the disease wiki to compare; ask your local plant-protection station when unsure. This article and app results are for reference and do not replace a professional diagnosis.</p>\n<p><em>Compiled from this site\'s "Apple black rot" disease wiki entry and editor-reviewed. Report errors via Feedback.</em></p>', 'category': 'tech', 'tags': '苹果,黑腐病,冬季清园,综合防治', 'is_featured': True, 'related_pest': '苹果黑腐病'},
]


def _titles():
    return [item['title'] for item in AGRI_INFO_ARTICLES]


def apply_agri_info_fix(NewsModel, PestModel=None, UserModel=None, dry_run=False):
    """幂等订正：下架不合规已发布记录 + upsert 3 篇自有农技资讯。

    :param NewsModel: 真实 `api.models.News` 或迁移里的历史模型（apps.get_model）
    :param PestModel: 用于把「苹果黑腐病」关联到文章；没有可传 None
    :param UserModel: 用于找 admin/首个 staff 作为作者；没有可传 None（作者留空）
    :param dry_run: True 时只计算、不写库
    :return: 摘要 dict（before/created/updated/unpublished/published_after）
    """
    seed_titles = _titles()
    published_before = list(
        NewsModel.objects.filter(is_published=True).order_by('id').values_list('id', 'title', 'category', 'source')
    )

    # 1) 任何「已发布但不符合公开口径」的旧记录 → 下架（保留草稿）
    disallowed = NewsModel.objects.filter(is_published=True).exclude(
        source=AGRI_SOURCE, category__in=PUBLIC_NEWS_CATEGORIES,
    )
    # 2) 明确列出的历史外部来源 id，无论当前分类/来源，一律下架（防止被改过分类后漏网）
    legacy = NewsModel.objects.filter(pk__in=LEGACY_EXTERNAL_IDS)
    unpublish_ids = sorted(set(disallowed.values_list('id', flat=True)) | set(legacy.values_list('id', flat=True)))

    # 3) 作者 / 关联病害
    author = None
    if UserModel is not None:
        author = (UserModel.objects.filter(username='admin').first()
                  or UserModel.objects.filter(is_staff=True).order_by('id').first())
    pest = None
    if PestModel is not None:
        pest = PestModel.objects.filter(name='苹果黑腐病').first()

    created, updated = [], []
    if not dry_run:
        disallowed.update(is_published=False, is_featured=False, published_at=None)
        legacy.update(is_published=False, is_featured=False, published_at=None)

    for art in AGRI_INFO_ARTICLES:
        obj = NewsModel.objects.filter(title=art['title']).order_by('id').first()
        if obj is None:
            created.append(art['title'])
            if dry_run:
                continue
            obj = NewsModel(title=art['title'])
        else:
            updated.append(obj.pk)
        for field in ('title', 'title_en', 'summary', 'content', 'content_en', 'category', 'tags'):
            setattr(obj, field, art.get(field, ''))
        obj.source = AGRI_SOURCE
        obj.source_en = AGRI_SOURCE_EN
        obj.external_url = ''
        obj.is_published = True
        obj.published_at = None
        obj.is_featured = bool(art.get('is_featured'))
        if author is not None:
            obj.author = author
        if not dry_run:
            obj.save()
            if pest is not None and art.get('related_pest') == '苹果黑腐病':
                obj.related_pests.set([pest])

    published_after = []
    if not dry_run:
        published_after = list(
            NewsModel.objects.filter(is_published=True).order_by('id').values_list('id', 'title', 'category', 'source')
        )
    return {
        'before_published': published_before,
        'unpublished_ids': unpublish_ids,
        'created': created,
        'updated_ids': sorted(updated),
        'published_after': published_after,
        'dry_run': bool(dry_run),
    }
