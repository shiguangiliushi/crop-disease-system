# 叶螨·地下害虫·根结线虫（P2-16/17/18）PDF 依据摘录

> 对应草稿：`螨虫地下害虫线虫三条_加厚草稿.json`
> 整理日期：2026-12-09｜核验方式：PDF 本地抽取 + 原文逐句核对；URL 全部 `curl.exe` 实测（见第三节）

---

## 一、本批 PDF 清单（7 份）

| 编号 | 文件名 | 机构 / 标题 | 页数 | 文本状态 | 用途 |
|---|---|---|---|---|---|
| P2-16_1 | `P2-16_多作物_叶螨（通用，除二斑叶螨外）_1.pdf` | University of Maryland《Greenhouse Biocontrol Website Article》 | 9 | 正常 | 温室生防、天敌旁证（与 P2-15 同一份） |
| P2-16_2 | `P2-16_…_2.pdf` | Clemson Extension《Management of Tomato Insects》 | 14 | 正常 | 叶螨防治药剂、作用机理类别与每季限次 |
| P2-17_1 | `P2-17_多作物_地下害虫（蛴螬_蝼蛄_小地老虎）_1.pdf` | UF/IFAS《Soil Insects in Florida》CV11100 | 9 | **Type3 位图字体错位编码**，已解码 | 寄主范围、为害方式、四大类群分述 |
| P2-17_2 | `P2-17_…_2.pdf` | Cole《Insects of Vegetables》(2004) | 37 | 正常 | 交叉核对（蔬菜害虫总览） |
| P2-17_3 | `P2-17_…_3.pdf` | Cornell（Kikkert）《Cutworms, Wireworms, Leaf Miners, Armyworms in Table Beets》 | 3 | 正常 | 地老虎行为、金针虫生活史、取样与 EPN |
| P2-18_1 | `P2-18_多作物_根结线虫_1.pdf` | Univ. of Arkansas《Control Root-Knot Nematodes in Your Garden》FSA7529 | 4 | 正常 | 生物学、抗性品种、轮作、覆盖作物、太阳能消毒 |
| P2-18_2 | `P2-18_…_2.pdf` | Univ. of Arizona《Root Knot Nematodes》BYG #60（2023-01-16） | 2 | 正常 | 症状、6 个龄期、21～28 天一代、防治仅限表土 |

### P2-17_1 解码说明
该 PDF 使用 Type3 位图字体，抽取出的文本是“错位 ASCII”：可打印字符每字符整体偏移，控制码承担标点。解码规则已验证：
- 可打印 ASCII（0x20–0x7E）→ `chr(ord+29)`；
- 控制码映射：`3`=空格、`16`=`-`、`17`=`.`、`18`=`,`、`19`=`(`、`20`=`)`、`21`=`:`、`22`=`;`、`25`=`'`、`26`=`"`；
- 原 PDF 中的逗号被丢弃，解码后句读略疏但事实完整，不影响引用。
产物：`参考PDF/_txt/P2-17_…_1_decoded.txt`（51 KB，已清洗控制字符，可正常 Read/Grep）。

---

## 二、逐条英文原句出处表

### 2.1 叶螨（P2-16_2 Clemson）

| 中文要点 | 英文原句 | 位置 |
|---|---|---|
| 菊酯＋有机磷桶混有效，但抗性与伤天敌，只能作最后手段 | “Tank mixes of pyrethroids and OP's are effective but a last resort due to resistance problems and effect on natural enemies.” | p.4 Management |
| 天敌被杀会导致再猖獗 | “Death of natural enemies will result in a resurgence problem.” | p.4 |
| 轮换类别、配合物理手段、化学与栽培生防结合 | “Rotate classes of insecticides and use physical agents.” / “Combine chemical, cultural, and biological control.” | p.4 |
| 联苯肼酯属 IRAC 25，仅杀螨，安全间隔期 3 天，每季仅 1 次 | “Acramite® (25) – bifenazate - mites only; 3 day phi, only one application/season.” | p.14 Spider Mites |
| 螺螨酯（此处为螺甲螨酯 spiromesifen）属 23，兼治粉虱，每季 3 次 | “Oberon® (23) - spiromefisen – activity against whitefly, too.; 3 applications/season.” | p.14 |
| 阿维菌素属 6，5 天内 2 次，无杀卵活性，有抗性 | “Agri-Mek® (6) – 2 applications in 5 days (no egg activity); resistance issues.” | p.14 |

> 说明：以上“每季次数”是美国标签口径，词条只借用“作用机理类别 + 轮换 + 杀卵/杀成螨区分”的方法论，**不把美国限次写成国内登记限制**。

### 2.2 地下害虫（P2-17）

| 中文要点 | 英文原句 | 来源 |
|---|---|---|
| 除土壤熏蒸外，地下害虫在佛罗里达是持续性难题 | “Soil insects are a constant problem in Florida unless soils are fumigated regularly.” | UF CV11100 p.1 |
| 从发芽种子到幼株根茎的各个部位都可受害 | “All plant parts from germinating seed to roots and stems of young developing plants are susceptible.” | 同上 |
| 危害从长势下降一直到死株 | “Damage ranges from reduced plant vigor to plant death.” | 同上 |
| 多数地下害虫寄主不挑，集中危害种子、幼苗、早期生长植株 | “Most soil insects are relatively indiscriminate in their choice of hosts. They generally feed on seed seedlings or plants that are in early stages of growth.” | 同上 |
| 取食点集中在细根、主根、茎基部 | “Their attack centers on the rootlets tap root or lower part of the plant stem.” | 同上 |
| 隧道、钻蛀、取食组织造成伤害；常因倒伏或维管束受损而死 | “Damage occurs from tunneling boring and consumption of plant tissue. The plant generally dies from breakage lodging or damage to the vascular system…” | 同上 |
| 受害组织成为土传病害入口 | “Damaged tissues may also become entry points for soil-borne disease.” | 同上 |
| 前作为草皮/草地时更重；难以取样预测 | “Soil insects are generally worse on crops planted after grass or turf. However it is difficult to sample for soil insects or predict their impact.” | 同上 |
| 防治以播前土壤处理为主，充分耙碎后交叉耙入；播前 1～3 周处理 | “Control measures often consist of preplant insecticide treatments in well-disced soil followed by immediate incorporation by cross discing… Treatment should take place from one to three weeks before seeding or transplanting.” | 同上 |
| 蝼蛄隧道在表土下、直径约 1/2 英寸，形似小型鼠道；以毒饵或土壤杀虫剂防治最佳 | “Tunnels just under the soil surface are about ),: inch in diameter and resemble miniature mole galleries. Mole crickets are controlled best by baits or applications of soil insecticides.”（`),:` 为解码后原数字符号，对应 1/2） | 同上 |
| 毒饵须在傍晚、土壤湿润、预计夜间温度 70 ℉ 以上时撒施 | “Baits must be broadcast in late afternoon on moist soils when warm evening temperatures 'F or above are anticipated.”（`'` 为解码后温度数值位） | 同上 |
| 蛴螬无足，取食表土下茎与主根；成虫不能飞、每年靠爬行扩散约半英里，也可随人为活动传播 | “the critical damage is caused by the grub-like legless larvae… feed below the soil surface on the stem and taproot. Adults are unable to fly but can spread ), to ;, mile per year by walking or be spread by human activities.” | 同上 |
| 蛴螬“几乎无法防治” | “Control is almost impossible…” | 同上 |
| 地老虎夜间活动，白天藏于土表残体或土块下，受惊卷成球 | “Worms are most active at night… often near the damaged plant readily rolling into a ball when disturbed.” | 同上 |
| 地老虎用毒饵防治，宜傍晚施 | “Cutworms can be controlled by baits which are best applied late in the afternoon.” | 同上 |
| 金针虫幼虫硬、细、有光泽，几乎危害所有作物 | “Wireworms are one of the most damaging soil insects and attack almost all types of crops… Larvae are hard slender and shiny.” | 同上 |
| 地老虎在茎基部咬断，把苗拖入土中；幼虫受扰卷成 C 形 | “Cutworms sever young plants near the soil line and pull the plant into the ground as they feed.” / “The larvae curl into a characteristic C-shape when disturbed.” | Cornell p.1 |
| 地老虎由南方迁飞、产卵于田边杂草，故田边受害更重；最优做法是只处理田边 | “Black cutworm moths fly up from the south and lay their eggs on weeds near field borders… damage is typically seen near field borders. The best control is to apply an insecticide along the edges of the field…” | Cornell p.1 |
| 夜间施药可直接接触虫体，效果更好 | “In a perfect world, insecticides would be applied in late evening or at night so that the chemical would directly contact the caterpillars.” | Cornell p.1 |
| Bt 需取食才有效，对大龄幼虫效果有限 | “While Bt's (Bacillus thuringiensis) are labeled, the caterpillars must ingest the product and it may not be very effective on large caterpillars.” | Cornell p.1 |
| 金针虫（叩甲幼虫）生活史 2～6 年，各虫态均可越冬 | “Click beetles have a long life-cycle, lasting 2 to 6 years. All stages overwinter…” | Cornell p.1 |
| 高风险田：长期草皮/牧草、小粒谷物后茬、杂草多的耕地、红/白三叶轮作一年以上、部分种类在黏湿土更重 | 高风险田项目列表 | Cornell p.2 |
| 取样：春秋季用 1/4 英寸孔筛筛土；设诱饵站；性诱监测成虫 | “Sampling for wireworms – fall/spring; sifting soil with ¼ inch hardware cloth” / “Bait stations…” / “Pheromone traps for monitoring adults” | Cornell p.2 |
| 昆虫病原线虫在甜菜等根菜上实测显著降低金针虫种群 | “CCE ENY Commercial Horticulture Program has tested EPNs in beets and other root crops and documented significant reductions in wireworm populations.” | Cornell p.2 |

### 2.3 根结线虫（P2-18）

| 中文要点 | 英文原句 | 来源 |
|---|---|---|
| 根结线虫是农业与景观环境中最具破坏性的线虫 | “Root knot nematodes (Meloidogyne spp.) are the most destructive nematode species in agricultural and landscape settings.” | Arizona p.1 |
| 寄主广，极难防治，易随土壤（工具、靴子）与植物材料传播 | “They are extremely difficult to control and can be spread easily from site to site in soil (for example, on tools, boots, etc.) and plant material.” | Arizona p.1 |
| 挖根查瘤即可识别 | “…digging up a few plants with symptoms, washing or gently tapping the soil from the roots, and examining the roots for galls.” | Arizona p.1 |
| 根结直径可达 1 英寸，阻碍水分养分传导，裂口让病原菌侵入 | “which may grow to as large as 1-inch in diameter… The water- and nutrient-conducting abilities of the roots are impaired… Galls may also crack or split open… allowing the entry of disease-causing microorganisms.” | Arizona p.1 |
| 症状似缺水缺肥：矮化、黄化、中午萎蔫，果少果小 | “Symptoms… include wilting, loss of vigor, yellowing, and other symptoms similar to a lack of water or nutrients.” / “Plants often wilt during the hottest part of the day, even with adequate soil moisture…” | Arizona p.1 |
| 砂土、温暖、经常灌溉的地块最重 | “Damage is most serious in warm, regularly irrigated, sandy soils.” | Arizona p.1 |
| 6 个阶段（卵＋4 个幼虫期＋成虫），夏季 21～28 天完成一代 | “Root knot nematodes go through six stages: an egg stage, four immature stages, and an adult stage. Many species can develop from egg to egg-laying adult in as little as 21 to 28 days during the warm summer months.” | Arizona p.1 |
| 防治以预防为主：卫生、抗性品种；不从污染区移土移苗；防灌溉水串流 | “The most reliable practices are preventive, including sanitation and selection of resistant plant varieties… Do not allow irrigation water from around infested plants to run off, as this spreads nematodes.” | Arizona p.1 |
| 番茄标签含 “N” 即抗根结线虫 | “Tomato varieties with the letter ‘N’ on the label are also somewhat resistant.” | Arizona p.1 |
| 休闲、轮作、太阳能消毒只能压低表土约 1 英尺的线虫，效果约一年 | “However, these methods reduce nematodes primarily in the top foot or so of the soil, so are effective only for about a year.” | Arizona p.1 |
| 堆肥/粪肥提高土壤保水能力，减轻线虫危害 | “Various organic amendments, such as compost and manure, can be added to the soil to reduce the impact of nematodes on crop plants.” | Arizona p.2 |
| 雌虫一次可产约 500 粒卵；砂土更严重 | “A female root-knot nematode… can lay up to 500 eggs at a time…” / “Root-knot nematodes tend to be more of a problem in sandy soils.” | Arkansas FSA7529 p.1 |
| 症状：矮化、黄化、中午萎蔫傍晚恢复、果少果小、整体衰退 | “Symptoms can include stunting, yellowing, wilting during the heat of the day with recovery at night, fewer and smaller fruit and general decline…” | Arkansas p.1 |
| 豆科根瘤只着生在根侧，须与根结区分 | “Nitrogen-fixing nodules are attached only to the sides of roots.” | Arkansas p.2 |
| VFN：V=黄萎、F=枯萎、N=根结线虫抗性 | “V = Verticillium wilt resistant; F = Fusarium wilt resistant; and N = root-knot nematode resistant.” | Arkansas p.2 |
| 抗性在高温下减弱，早播有助 | “The nematode resistance gene tends to be less effective during hot weather… early planting would help.” | Arkansas p.2 |
| 线虫自身一年只移动约 3～4 英尺，靠土壤与病根传播 | “Although nematodes do not move far on their own (probably 3 to 4 feet in a season), anything that moves soil or infected plant roots… will also move the nematodes.” | Arkansas p.2 |
| 工具用 1 份漂白水＋9 份水消毒 | “…can be disinfected by brushing, dipping or spraying with a solution of one part household chlorine bleach to nine parts water.” | Arkansas p.2 |
| 西兰花、花椰菜、高粱、谷子（连种 2 年）、黑麦冬覆盖可降低虫口 | “Broccoli, cauliflower, grain sorghum or millet (for bird feed) can lower root-knot numbers, particularly if they are grown for two consecutive years. Rye, grown as a winter cover crop, may also help…” | Arkansas p.3 |
| 万寿菊 Tangerine / Petite Harmony / Petite Gold，7 英寸株行距，至少长 2 个月后翻压 | “The varieties Tangerine, Petite Harmony or Petite Gold have been shown to lower root-knot nematode populations. Marigolds should be planted in rows 7 inches apart, and plants should be spaced 7 inches apart within the rows… Allow the marigolds to grow at least 2 months, then plow them under.” | Arkansas p.3 |
| 勿用 Tangerine Gem 及杂交种，可能反而增加线虫 | “Do not plant Tangerine Gem or hybrid marigolds as they may actually increase nematodes.” | Arkansas p.3 |
| 油菜 Humus、Dwarf Essex 翻压有效 | “Two varieties of canola, ‘Humus’ and ‘Dwarf Essex,’ have been reported to contain high levels of the nematode-toxic compounds.” | Arkansas p.3 |
| 休闲＋黑膜、每两周翻耕除草 | “Fallow by tilling an area a couple of times, then cover with black plastic until the following spring.” | Arkansas p.3 |
| 太阳能消毒：2～4 mil 透明膜，灌湿后覆膜至少 2 个月，6～7 月最佳 | “Immediately place a 2- to 4-mil clear piece of plastic over the area… allow the plastic to stay in place for at least two months, preferably during June and July…” | Arkansas p.4 |
| 家庭园艺无化学杀线剂/熏蒸剂可用 | “Nematicides are not suitable for home garden use.” | Arkansas p.2 |

---

## 三、国内官方来源实测表（本轮 16 个 URL 全 200）

| 用途 | 来源 | 状态 | 关键取值 |
|---|---|---|---|
| 叶螨 | 陕西省农业农村厅《子洲：茄子红蜘蛛预报与防治》 | 200 / 36.4 KB | 5 天一代、一年 10 多代；28 ℃、RH 35%～55%；螨田率 38%、螨株率 25%、单叶 24 头；上午 10 点前结束施药 |
| 叶螨 | 信阳市农业农村局《蔬菜生产高温干旱灾害风险研判》 | 200 / 25.6 KB | 高温干旱促红蜘蛛、粉虱、蚜虫、蓟马暴发；60 目防虫网、黄板 20～30 张/亩、释放捕食螨 |
| 叶螨 | 黄冈市农业农村局《入夏后蔬菜生产技术指导意见》 | 200 / 32.3 KB | 释放智利小植绥螨防治红蜘蛛；上午 8 点前或下午 5 点后施药 |
| 叶螨 | 科普中国《红蜘蛛为害西甜瓜以螨治螨更安全》 | 200 / 53.8 KB | 益害比 1∶20 或 3000～9000 头/亩；2 周后再放一次；中心株 60 头/株 |
| 地下害虫 | 陕西省农业农村厅《榆林：农作物地下害虫综合防控技术》 | 200 / 46.4 KB | 灯诱 30～50 亩一盏；糖醋液 6∶3∶1∶10∶1；绿僵菌/白僵菌随种肥沟施；药土与灌根；毒饵配方 |
| 地下害虫 | 定西市农业农村局《农作物地下害虫化学防治有妙招》 | 200 / 13.2 KB | 种衣剂 1∶300～400；3% 辛硫磷颗粒剂 3～4 kg/亩；30% 敌百·辛硫磷 300～500 倍、每株 100～200 mL；辛硫磷禁与碱性肥混用 |
| 地下害虫 | 荆州市农业农村局《杀灭地下害虫的10大方法》 | 200 / 49.2 KB | 2% 吡虫啉颗粒剂 1000～2000 g/亩；毒草诱杀；毒饵；杨树枝把 |
| 地下害虫 | 榆林市农业农村网《米脂县：结合春播综合防治地下害虫》 | 200 / 40.8 KB | 四类害虫症状诊断（断口整齐/乱麻状＋隧道/茎基咬断/根茎小孔）；毒饵 1～1.5 kg/亩 |
| 线虫 | 陕西省农业农村厅《甘泉：大棚蔬菜根结线虫发生现状与综合防治技术》 | 200 / 41.2 KB | 葱蒜/玉米轮作 2～3 年；南瓜砧嫁接；淡紫拟青霉处理育苗土；深翻 30 cm；噻唑膦 1.3～2 kg/亩；阿维菌素灌根 |
| 线虫 | 承德市农业农村局《早春蔬菜换茬期需严防线虫“骚扰”》 | 200 / 14.5 KB | 灌根 3 天后全棚冲施、半月一次连 2～3 次；杀线后配生根剂与防菌肥；厚孢轮枝菌 |
| 线虫 | NY/T 5414—2026《瓜类根结线虫病测报及防控技术规范》 | 200 / `application/pdf` / 1.41 MB | 闷棚 30 cm 深翻＋含水量 60%～80%＋≥15 d；棉隆/威百亩密封 20 d、敞气 15 d；表 G.1 药剂清单 |
| 线虫 | DB 6111/T 152—2024《大棚黄瓜根结线虫病综合防治技术规程》 | 200 / `application/pdf` / 315 KB | 10% 噻唑膦 2 kg/667 ㎡；0.5% 阿维菌素 3～5 kg/667 ㎡；10.5% 阿维·噻唑膦 1.8 kg/667 ㎡ |
| 登记 | PD20181662 43% 联苯肼酯 SC | 200 | 豇豆二斑叶螨 20～30 mL/亩、兑水 30～50 kg、5 天、每季 1 次 |
| 登记 | PD20096837 43% 联苯肼酯 SC | 200 | 辣椒茶黄螨 20～30 mL/亩、5 天、每季 2 次 |
| 登记 | PD20211866 0.06% 噻虫胺颗粒剂（药肥） | 200 | 马铃薯蛴螬 25～41 kg/亩、沟施、每季 1 次 |
| 登记 | PD20181038 10% 阿维·噻唑膦 ME | 200 | 黄瓜根结线虫 1500～1800 mL/亩、兑水 750 kg、每株 200～250 mL、每季 1 次 |
| 登记 | PD20250325 21% 阿维·噻唑膦 EW | 200 | 黄瓜根结线虫 750～1000 mL/亩、兑水 720 kg、每季 1 次 |
| 登记（对照，不适用蔬菜） | PD20250083 1% 氯虫·噻虫胺颗粒剂 | 200 | 仅玉米小地老虎 / 玉米蛴螬 2000～3000 g/亩 |

---

## 四、按口径的取舍

**① 地下害虫：蔬菜上的登记是真空，必须如实写出，不能编。**
本轮把 icama 上“蛴螬 / 小地老虎”相关登记逐一核过，结果全部落在大田作物与草坪：噻虫胺颗粒剂在花生（40～50 kg/亩）、小麦（30～50 kg/亩）、玉米（40～50 kg/亩）、马铃薯（25～41 kg/亩）、草坪（4000～5000 g/亩）；氯虫·噻虫胺颗粒剂只在玉米（2000～3000 g/亩）。番茄、黄瓜、甘蓝等蔬菜**没有**直接对应的登记。因此词条把“马铃薯蛴螬（PD20211866）”写进登记段，同时明说“玉米登记不适用蔬菜”，其余按地方植保方案写辛硫磷颗粒剂、敌百·辛硫磷灌根、毒饵，并逐项标注“须核对本作物标签”。

**② 叶螨：只用“同属参证”，不外推剂量。**
条目限定“除二斑叶螨外”，而 icama 上唯一对得上叶螨的蔬菜登记恰恰是豇豆二斑叶螨（PD20181662）。处理办法：把它作为同属参证引用并注明“不能外推到朱砂叶螨、截形叶螨”；辣椒茶黄螨（PD20096837）只作同类作物杀螨剂参证，并明确茶黄螨属跗线螨科、非叶螨。Clemson 讲义里的“每季 1 次/3 次”是美国标签，词条只取“机理类别＋轮换＋杀卵与杀成螨区分”的方法论。

**③ 不写境外商品名。**
Clemson 原文的 Acramite、Oberon、Kanemite、Portal、Agri-Mek 一律换成有效成分与 IRAC 类别（联苯肼酯 25、螺甲螨酯 23、哒螨灵 21A、阿维菌素 6）；Arkansas 的番茄品种名单、Arizona 的 Neemagard 砧木等商品/品种名不进入词条，只保留 VFN、字母 N 这类可核验的标注规则。

**④ 数字只保留能回溯的。**
- 蝼蛄隧道直径 1/2 英寸、毒饵夜温 70 ℉：UF 原文（解码后数字位为符号，已按上下文还原，词条只写“约 1/2 英寸”“夜温 70 ℉ 以上”）。
- 雌虫 500 粒卵、6 个龄期、21～28 天一代、3～4 英尺/年：Arkansas / Arizona 原文。
- 捕食螨 3000～9000 头/亩、1∶20、60 头/株：科普中国原文；50～150 头/㎡：植保技术资料，词条已标注来源层级。
- 防治阈值：国内文件只有“虫口密度高的地块”“发生严重地区”的定性表述，词条不编具体阈值，叶螨的 5～10 头/叶、10%～15% 螨株率明确标为“生产常用参考值、需按作物校正”。

**⑤ 弃用与不入库。**
- Arizona 明确“家庭园艺无化学杀线剂与熏蒸剂”，与国内设施蔬菜有登记不矛盾，词条按场景分开写，不合并成一句矛盾表述。
- Cole《Insects of Vegetables》37 页只作总览交叉核对，未单独引用其具体数值。
- UMD 温室生防与 P2-15 为同一份文件，只作天敌旁证，不重复计为独立来源。
- 敌百虫、辛硫磷、敌百·辛硫磷均为地方文件原样引用，不因“老药”而删除，但一律附“核对本作物标签、遵守安全间隔期”。
- 毒死蜱等蔬菜限用/禁用农药全程未写入。

---

## 五、生成词条与维度覆盖

| 词条 | category | 7 维度字数（症状/规律/农业/化学/生态/物理/监测） | sources |
|---|---|---|---|
| 叶螨（红蜘蛛：朱砂叶螨、截形叶螨） | disease | 255 / 271 / 208 / 447 / 276 / 224 / 366 | 8 |
| 地下害虫（蛴螬、蝼蛄、小地老虎、金针虫） | disease | 283 / 360 / 284 / 707 / 262 / 315 / 438 | 9 |
| 根结线虫（南方根结线虫） | disease | 283 / 284 / 611 / 785 / 322 / 418 / 416 | 8 |

命名口径：害虫条目 category 仍记 `disease`（与既有“番茄二斑叶螨（白蜘蛛）”一致）；叶螨条名后括注“红蜘蛛：朱砂叶螨、截形叶螨”，并在 scientific_name 中注明二斑叶螨另设专条，避免与现有词条重复。

---

## 六、仍未闭环

1. **蔬菜地下害虫登记缺口**：目前只找到马铃薯（蛴螬）一条可用的食用作物登记。若要给番茄、甘蓝写出确切登记，需要继续在 icama 按“作物＝番茄/甘蓝 + 防治对象＝蛴螬/地老虎”逐条筛，本轮未穷尽；词条已按“缺口如实写”的方式处理，不虚构。
2. **叶螨在茄果类上的登记**：朱砂叶螨、截形叶螨在番茄、茄子、辣椒上是否有专属登记未核到，PD20181662 只能作同属参证。
3. **NY/T 5414—2026 全文**：本轮只读到公开的 PDF 片段（范围、闷棚、土壤消毒、表 G.1），测报调查的具体取样方法与分级指标未逐页核对，词条中的“按标准开展调查”为概括表述。
4. **DB 6111/T 152—2024** 与 **DB 42/T 669** 等地方标准只取了药剂表，未核对其轮作与抗性品种条款。
5. **P2-17_1 解码残留**：数字位在 Type3 编码中被符号替代（如 `),:`、`;,`），已按上下文还原为 1/2、1/4 等，但若后续要引用更精确的数值（如具体温度、虫口密度），需回原始 PDF 图像页人工确认。
6. 三条草稿尚未并入 `作物病害知识库_校准版.json`，也未跑幂等导入；合并时机待用户确认。
