# -*- coding: utf-8 -*-
"""NBS TOON · словари авто-режиссёра (русский, казахский, английский). Слова заданы основами: «волк» ловит «волка», «волку»…
Основа с $ на конце — только точное слово. Чем больше словарь, тем точнее картинка; текст и голос могут быть любыми."""
import unicodedata

ROLES = """
man|мужчин мужик парен парн человек дядя дяде дядю ер$ адам кісі жігіт man$ guy men$ person stranger незнаком путник гость гостя гостю гостем хозяин хозяина прохож қонақ пациент науқас
woman|женщин девушк тётя тетя тете тётю әйел келіншек woman lady women
boy|мальчи пацан сын$ сына сыну сынок сыном ұл$ ұлы бала$ балаға баланы бала- boy son$ kid$ lad
girl|девочк дочь дочк дочер дочер қыз$ қызы қызға girl daughter
baby|младен малыш ребён ребен сәби бөбек нәресте baby infant
oldman|старик старец старц шал$ шалды қарт қария old-man
grandpa|дед$ деда деду дедушк дедул ата$ атасы атам grandpa grandfather дедом
grandma|бабушк бабул бабк старух старушк әже$ әжесі әжем кемпір grandma grandmother granny
mother|мама маме маму мамой мамин мать матер матушк ана$ анасы анам шеше mom mother mum мамы
father|папа папе папу папой отец отц әке dad father
king|корол царь царя царю царём цар$ патша император король king emperor tsar
queen|королев цариц императриц ханым queen empress
prince|принц$ принца принцу царевич ханзада prince принцем
princess|принцесс царевн ханшайым princess
khan|хан$ хана хану ханом ханы ханды ханның султан sultan khan
batyr|батыр богатыр воин витяз жауынгер warrior
knight|рыцар сері knight
soldier|солдат боец бойц военн сарбаз әскер soldier army$
police|полиц милиц сақшы police cop$ officer policeman
doctor|врач доктор дәрігер хирург doctor surgeon
nurse|медсестр мейірбике nurse
teacher|учител учительниц препод профессор мұғалім ұстаз teacher professor
student|ученик учениц студент школьник оқушы student pupil
scientist|учён учен$ ученый ученого изобретател ғалым scientist inventor
farmer|фермер крестьян диқан шаруа farmer peasant
shepherd|пастух чабан шопан қойшы shepherd
merchant|купец купц торгов продав саудагер merchant trader seller
thief|вор$ вора воры вору ворам грабител разбойн бандит ұры қарақшы thief robber bandit thieves вором ворам
pirate|пират pirate
wizard|колдун волшебник маг$ мага магу чароде сиқыршы wizard mage sorcerer
witch|ведьм колдунь мыстан witch
chef|повар аспаз chef
builder|строител рабоч құрылысшы жұмысшы builder worker
business|бизнесмен предпринимател кәсіпкер менеджер businessman entrepreneur manager
boss|начальник босс$ босса боссу директор бастық boss director
programmer|программист хакер айтишник programmer hacker developer coder
athlete|спортсмен футболист боксёр боксер бегун спортшы athlete player runner boxer
astronaut|космонавт астронавт ғарышкер astronaut
firefighter|пожарн өртсөндіруші firefighter fireman
pilot|пилот лётчик летчик ұшқыш pilot
judge|судья судьи судье судью judge
elder|мудрец мудрец старейшин аксакал ақсақал мулла имам sage elder визир уәзір vizier
monk|монах monk
robot|робот андроид robot android
alien|инопланет пришелец пришельц alien
ghost|призрак привиден елес аруақ ghost
zombie|зомби zombie
angel|ангел періште angel
devil|дьявол чёрт черт$ черта демон сатан шайтан devil demon
clown|клоун clown
singer|певец певиц певц әнші singer
hunter|охотник аңшы hunter
fisherman|рыбак балықшы fisherman
sailor|моряк матрос капитан теңізші sailor captain
cowboy|ковбой cowboy
ninja|ниндзя ninja
hero|супергеро герой героя герою қаһарман hero superhero
detective|детектив сыщик следовател тергеуші detective
servant|слуга слуги слугу слуге служанк қызметші құл$ servant slave слугой
beggar|нищий нищего нищему бедняк кедей қайыршы beggar
rich|богач бай$ байдың байға миллионер rich$ millionaire бая баю баем
bride|невест қалыңдық bride
groom|жених күйеу groom
akyn|акын ақын жырау поэт poet bard
man2|брат брата брату аға$ ағасы іні$ інісі муж$ мужа мужу күйеуі сосед көрші друг$ друга другу дос$ досы brother husband neighbor friend мужем мужу
woman2|сестр әпке қарындас жена$ жены жене жену әйелі подруг wife sister женой жены жене жену
"""
ROLE_ALIAS = {'man2': 'man', 'woman2': 'woman'}
ANIMALS = """
🐺|волк волч қасқыр бөрі wolf wolves
🦊|лиса лисы лисе лису лисой лисиц лис$ түлкі fox
🐻|медвед мишк аю$ аюды аюға bear
🐰|заяц зайц зайч кролик қоян rabbit hare bunny
🐕|собак пёс$ пес$ пса псу щен ит$ итті итке күшік dog puppy
🐈|кот$ кота коту котом коты кошк котён котен котик мысық cat kitten
🦁|лев$ льва льву львы арыстан lion львом
🐅|тигр жолбарыс tiger
🐎|лошад конь коня коню конём коне кони жеребец жеребц скакун атқа атпен жылқы тұлпар арғымақ horse stallion
🐪|верблюд түйе camel
🐄|коров сиыр cow
🐂|бык$ быка быку быки бұқа өгіз bull ox$ быком
🐑|овц овеч баран қой$ қойлар қойды sheep ram$ lamb
🐐|коза козы козу козе козёл козел козл ешкі goat козой
🐖|свин поросён поросен шошқа pig
🐁|мыш мышк тышқан mouse mice
🐀|крыс егеуқұйрық rat$
🐘|слон піл$ пілді elephant
🐒|обезьян мартышк маймыл monkey ape$
🐔|куриц курочк тауық chicken hen$
🐓|петух петуш әтеш rooster
🦆|утк утён утен үйрек duck
🦢|гусь гуся гуси лебед қаз$ аққу goose swan гусю гусем
🦅|орёл орел орла орлу орлы бүркіт қыран eagle орлом
🦉|сова совы сове сову үкі owl совой
🐦|птиц птичк воробе ворон құс$ құстар торғай қарға bird sparrow crow raven
🕊️|голуб көгершін dove pigeon
🦜|попуга тотықұс parrot
🐧|пингвин penguin
🐸|лягуш жаба жабы бақа frog toad
🐢|черепах тасбақа turtle tortoise
🐍|змея змеи змею змей$ змеё жылан snake serpent
🐊|крокодил қолтырауын crocodile alligator
🐉|дракон айдаһар dragon
🦖|динозавр dinosaur
🐋|кит$ кита киту whale
🐬|дельфин dolphin
🦈|акул shark
🐟|рыба рыбу рыбы рыбе рыбк балық fish
🐙|осьминог octopus
🦀|краб crab
🐝|пчел пчёл ара$ bee
🦋|бабочк көбелек butterfly
🐜|мурав құмырсқа ant$ ants
🕷️|паук өрмекші spider
🦔|ёж$ еж$ ежа ежик ёжик кірпі hedgehog ежу ежом ежи
🦌|олен бұғы deer
🐿️|белк тиін squirrel
🫏|осёл осел осла ослу ослик есек donkey ослом
🦒|жираф giraffe
🦓|зебр zebra
🦘|кенгуру kangaroo
🐼|панд panda
🐆|леопард барс қабылан leopard
🐌|улитк snail
🦇|летучая bat$
🦄|единорог unicorn
"""
PLACES = """
steppe|степ далада далаға даланы жайлау юрт киіз steppe prairie
village|деревн село$ селе селу селом аул$ аула ауле ауыл поселок посёлк village
city|город улиц проспект площад крыш шатыр roof rooftop қала$ қалада қалаға көше city street town downtown
park|парк саябақ сквер park
forest|лес$ леса лесу лесом лесн лесах тайг орман тоғай forest woods
jungle|джунгл тропик jungle
mountain|гора горы горе гору горах горн скал утёс тау$ тауда тауға тауы шың mountain cliff peak
desert|пустын шөл$ шөлде құм$ desert
beach|пляж берег жағажай жағасы beach shore coast
sea|море моря морю морем океан теңіз мұхит sea$ ocean
river|река реки реке реку рекой речк озер озёр өзен көл$ көлге дария river lake
farm|ферм поле$ поля полю полях егін farm field$
garden|сад$ сада саду садом огород бақ$ бақта бау$ garden
road|дорог трасс шоссе путь пути жол$ жолда жолға road highway
snow|арктик антаркт полюс тундр ледник arctic polar tundra glacier
cave|пещер үңгір cave
space|космос луна луне луну луны планет ғарыш space$ moon planet
underwater|подводн дно$ дне$ underwater
battlefield|битв сражен война войне войну войны бой$ бою соғыс шайқас майдан battle war$ battlefield
castle|замок замк крепост қамал castle fortress
palace|дворец дворц тронн трон$ трона троне тақ$ сарай palace throne
market|рынок рынк базар ярмарк bazaar market
stadium|стадион арен stadium arena
cemetery|кладбищ могил зират бейіт cemetery grave graveyard
island|остров арал island
volcano|вулкан жанартау volcano
playground|детск playground
airport|аэропорт әуежай airport
port|порт$ порта порту пристан гаван айлақ port$ harbor dock
home|дом$ дома домой доме дому квартир комнат үй$ үйде үйге үйі пәтер бөлме home house room apartment
kitchen|кухн асүй kitchen
bedroom|спальн жатын bedroom
classroom|школ класс$ класса классе урок мектеп сынып сабақ school class$ classroom lesson
office|офис кабинет контор кеңсе office
hospital|больниц госпитал клиник палат аурухана емхана hospital clinic
shop|магазин лавк супермаркет дүкен shop store supermarket
cafe|кафе ресторан столов чайхан дәмхана cafe restaurant diner
prison|тюрьм темниц түрме абақты зындан prison jail dungeon
lab|лаборатор зертхана lab$ laboratory
library|библиотек кітапхана library
court|суд$ суда суде court trial
temple|мечет храм церк собор мешіт mosque temple church
factory|завод фабрик цех$ зауыт factory plant$
gym|спортзал тренаж gym
stage|сцен театр концерт сахна stage theater concert
bank|банк$ банка банке банку bank
garage|гараж мастерск garage workshop
ship|корабл палуб кеме ship$ deck$
train|поезд вагон пойыз train
"""
TIMES = """
night|ночь ночи ночью ночн полноч түн$ түнде түні night midnight
sunset|вечер закат сумерк кеш$ кешке кешкі sunset evening dusk
dawn|рассвет утро утра утром заря зарю таң$ таңда таңертең dawn morning sunrise
day|день$ днём днем полдень күндіз noon daytime day$
"""
WEATHER = """
rain|дожд ливень ливн жаңбыр rain
storm|гроза грозы грозу буря бури бурю шторм молни дауыл найзағай storm thunder lightning
snow|снег снеж метел вьюг зима зимой зиму зимн қар$ қарлы боран қыс$ қыста snow blizzard winter
fog|туман тұман fog mist
wind|ветер ветр жел$ желді wind
leaves|осен күз$ күзде autumn
petals|весна весной весну весен көктем spring$
"""
# действие | флаги (m — движение, h — берёт предмет в руку, e=эмоция, x=эмодзи над головой) | основы
ACTIONS = """
walk|m|шёл шел$ шла$ шли$ идёт идет идут пошёл пошел пошла пошли пришёл пришел пришла пришли вошёл вошел вошла подош отправил гуля шага приход вернул верн барды барып келді келіп жүрді жүріп кірді шықты walk went came goes arrive enter return идёш идеш идём идем иду$ шагае возвраща заход подход входи
exit|m|ушёл ушел ушла ушли уход вышел вышла уехал кетті кетіп leave left$ gone уходи выходи уезжа ухожу
run|m|бежа бежи бегом побеж прибеж примчал мчал торопил спеш гнал погнал погон жүгір шапты run$ ran$ rush hurr chase бегу бегае
flee|m|убеж убега умчал сбежал удрал скрылся скрылась қашты қашып қашып escape flee fled
sneak|m|крал$ кралс подкрал крадуч тайком sneak creep
ride|m|ехал поехал едет приехал скакал прискакал поскакал верхом мінді мініп шауып rode ride riding drove drive едеш едут едем еду$
fly|m|летел летит лета взлет полет прилет ұшты ұшып fly flew flying летиш лечу
talk||сказал сказала говор ответ спросил спроси спрашива попросил попросила просил просит рассказ объясн прошепт шепн позвал произн заявил молвил деді дейді айтты айтып сұрады жауап said says say$ told ask answer whisper speak tell replied explained зовёт зовет
shout|x❗|крич крикн закрич воскликн заора айқайла айғай shout yell scream
think|x💭|дума подума задума размышл мечта вспомн ойла ойлан арманда think thought wonder dream remember считае мечтае
laugh|e=laugh|смея засмея рассмея хохот улыб улыбае улыбну күлді күліп laugh smile giggle смеёт смеет смеёш смееш
cry|e=cry|плака плаче заплак рыда слёз слез жылады жылап cry cried wept tears sob
angry|e=angry x💢|злил злит разозл рассерд сердит гнев ярост ашулан ашуы angry furious rage
scared|e=scared|испуг боял боит страх ужас дрожа қорықты қорқып үрей scared afraid fear terrified panic пугае боиш
surprised|e=surprised x❗|удив изумил поражён поражен шок$ шоке таңғал таң$ surprised shocked amazed
happy|e=happy|радост обрадов счастлив весел рад$ рада$ қуанды қуанып бақытты happy glad joy delight радуе
sad|e=sad|груст печал тоск расстро несчаст қайғы мұң$ мұңай sad upset unhappy grief
love|e=love x❤️|любил любит любов влюб полюб целов поцел сүйді сүйеді ғашық махаббат love loved kiss целует
sleep|e=sleep x💤|спал спит спать уснул заснул дрема ұйықта ұйқы sleep slept asleep nap$ спиш засыпа
dead|e=dead|умер умир погиб убит убил мёртв мертв өлді өліп қайтыс die$ died dead killed
fall|e=pain|упал упала упали пада свалил рухнул споткну құлады құлап fell fall$ collapse trip$ tripped
jump||прыг подпрыг скака секір jump leap hop$
dance|x🎵|танц пляс биле dance
punch|e=angry|драл дерутся драк ударил удар бил$ бьёт бьет побил избил напал нападал атаков төбелес ұрды соқты fight fought punch hit$ attack beat
kick||пнул пинал пинок тепті kick
shoot|h|стрел выстрел оқ$ shoot shot$
throw||бросил броса кинул кида швыр метнул лақтыр throw threw toss
carry|h|нёс$ нес$ несла несли принёс принес притащ вёз вез$ көтерді көтеріп әкелді carry carried brought bring несёт несет несёш несеш несут везёт везет
push||толкал толкну итерді push shove толкае
pull||тянул тяну тащил тартты pull drag тянет тянеш тащит тащиш
dig|h|копал копа выкоп рыл$ қазды қазып dig dug роет роеш
build|h|строил постро чинил починил ремонт соқты құрды build built repair fix$ fixed строит строиш чинит чиниш
write|h|писал пишет напис запис жазды жазып write wrote пишеш рисует рисуеш рисовал
type||печата программир кодил typed typing coding
read|h|читал читает прочита оқыды оқып read читаеш
phone|h|звонил позвон набрал қоңырау call$ calls$ called phoned звонит звониш
eat|h|ела$ ели$ ест$ едят поел кушал съел съела обедал ужинал завтракал жеді жеп eat ate ешь$ кормит кормиш кормил
drink|h|пил$ пила$ пьёт пьет выпил напил ішті ішіп drink drank пьёш пьеш
cook|h|готовил готовит варил варит жарил пёк$ пек$ пісірді cook bake boil fry
swim||плыл плава плывёт купал жүзді жүзіп swim swam плывёш плывеш плывут
climb||лез$ залез взобра карабк өрмеле climb лезет лезеш залеза
hug|e=happy|обнял обним құшақ hug embrace
give|h|дал$ дала$ дали$ отдал подарил вручил протянул берді беріп сыйла give gave gift offer даёт дает даёш даеш дарит дариш делит делиш вруча кладёт кладет кладёш положил
take|h|взял взяла схватил забрал нашёл нашел нашла украл похит алды алып тапты ұрла take took grab found steal stole берёт берет берёш береш забира хвата крадёт крадет ворует находи подобрал поднял подняла поднима ловит ловиш поймал
pray||молил молит намаз дұға pray prayer
bow||поклон кланя иіл bow$ bowed
beg|e=sad|умолял упраш жалын beg$ plead
kneel||колен тізе kneel knelt
wave||махал махнул помахал привет здравств сәлем прощай прощал қош$ wave hello goodbye greet машет машеш
point||указал показал көрсет point$ pointed show$ showed показыва указыва
order|e=angry x❗|приказ велел повелел бұйыр order command
cheer|e=happy|победил победа победу выиграл ура$ ликова жеңіс жеңді ұтты win$ won$ victory celebrate cheer побежда
clap||аплод хлопа clap applaud
sit||сидел сидит сел$ села$ сели$ сидя отыр sat$ sit$ садит садиш сидиш
hide|e=scared|спрят пряч тығыл жасырын hide hid$
look||смотр увидел увидела погляд взглян заметил огляд наблюда қарады қарап көрді көріп look saw$ watch notice видит видиш видят замеча ищет ищеш искал слышит слышиш услышал
buy|h|купил покупа продал продаёт платил заплат сатып сатты buy bought sell sold pay$ paid
sing|x🎵|пел$ пела$ поёт поет спел ән$ әндет sing sang
play|x🎵|играл играет сыграл ойнады ойнап played playing
fish|h|рыбач удил fishing
harvest||сажал посад сеял собирал урожа екті жинады plant$ planted harvest gather
wait||ждал ждёт ждет подожд күтті күтіп wait ждёш ждеш
guard||стоял стоит охран карау тұрды stand stood guard стоиш
cough|e=sick|болел заболел кашл ауырды сырқат sick ill$ cough болеет болееш
shiver||мёрз мерз замёрз замерз холодно тоңды cold$ freez froze дрожи
stagger|e=tired|устал утом шаршады tired exhausted устаёт устает устаёш устаеш
hurt|e=pain|ранен ранил ранили больно жаралан hurt wound injur
shrug||пожал знал$ білмеді shrug
nod||соглас кивнул келісті agree nod$
no||отказ отказал refuse refused
salute||салют honor salute
stretch||проснул потянул оянды woke wake просыпа
help|e=happy|помог спас$ спасл көмектес құтқар help save$ saved rescue спасает спасаеш лечит лечиш вылечил тушит потушил
teach||учил обучал үйретті teach taught учит$ учиш$
idea|e=happy x💡|придумал придумала понял поняла догадал осенило түсінді тапты$ realized understood idea$ идея идею понима
ask|x❓|
"""
ACT_OF = {'exit': 'walk', 'flee': 'run', 'shout': 'talk', 'happy': 'cheer', 'sad': 'cry', 'surprised': 'scared', 'love': 'hug', 'order': 'point', 'build': 'hit', 'buy': 'give', 'take': 'give', 'help': 'give', 'teach': 'pointup', 'ride': 'walk', 'look': 'look', 'think': 'think',
          'punch': 'punch', 'shoot': 'aim', 'cheer': 'cheer', 'idea': 'pointup'}
DEFAULT_HOLD = {'shoot': '🏹', 'dig': '⛏️', 'build': '🔨', 'write': '✏️', 'read': '📖', 'phone': '📱', 'eat': '🍗', 'drink': '🥤', 'cook': '🥄', 'fish': '🎣', 'buy': '💰', 'sing': '🎤', 'play': '🪕'}
FXWORDS = """
explosion|взрыв взорв бомб жарыл explosion explode bomb blast
fire|пожар огон огн костёр костер костр горел горит пламя өрт$ жалын fire$ fires$ flame burn$ burning bonfire
magic|волшеб магия магии маги$ чудо чуда заклин сиқыр magic spell miracle
sparkle|сокровищ клад$ клада золот қазына алтын treasure gold shine
hearts|свадьб махаббат wedding married
confetti|праздник юбиле тойда тойға мереке holiday party birthday
smoke|дым$ дыма дыму түтін smoke
shake|землетряс зілзала затряс earthquake
money|деньг денег богатств ақша money cash
"""
MOODS = {'epic': 'битв войн батыр воин герой побед сражен army battle war hero victory жеңіс соғыс хан', 'sad': 'умер плак груст печал одинок died cry sad lonely өлді жыла қайғы', 'tension': 'страх опасн вор погон враг беда danger thief chase enemy scared қорқ қауіп ұры',
         'mystery': 'тайн секрет колдун волшеб загадк призрак mystery secret magic ghost wizard құпия сиқыр'}
# предметы: эмодзи | основы (ru kk en). Английский дополняется автоматически из Юникода.
OBJECTS = """
🗡️|меч$ меча мечом мечи сабл клинок клинк кинжал қылыш семсер sword blade dagger
🏹|лук$ лука луком стрел садақ жебе bow$ arrow
🛡️|щит қалқан shield
🔫|пистолет ружь оружи автомат мылтық gun pistol rifle weapon
🪓|топор балта axe
🔨|молот балға hammer
⛏️|кирк лопат күрек pickaxe shovel
🔪|нож$ ножа ножом пышақ knife
🪄|палочк жезл wand
👑|корон тәж crown
💍|кольц перстен жүзік сақина ring$
💎|алмаз бриллиант драгоцен кристалл гауһар diamond gem jewel crystal
💰|золот монет мешок мешк деньг денег клад сокровищ богатств алтын ақша қазына теңге gold coin money treasure
💵|доллар купюр зарплат dollar salary cash
🔑|ключ кілт key$
🚪|двер есік door
📖|книг кітап book
📜|свиток письмо письма письму грамот указ хат$ scroll letter
✏️|карандаш ручк қалам pencil pen$
📱|телефон смартфон phone smartphone
💻|компьютер ноутбук компьютер laptop computer
📺|телевизор теледидар tv$ television
📷|фотоаппарат камер camera
🔦|фонар шам$ flashlight lantern lamp
🕯️|свеч шырақ candle
⏰|часы часов будильник сағат clock watch$ alarm
🗺️|карт$ карта карту карте map
🧭|компас compass
🔭|телескоп telescope
🔬|микроскоп microscope
🧪|зель пробирк эликсир potion elixir
💊|лекарств таблет дәрі medicine pill
💉|шприц укол syringe injection
🎁|подар сыйлық gift present
🎈|шар$ шарик balloon
⚽|мяч доп$ ball football soccer
🏆|кубок приз награ трофе жүлде trophy prize award cup$
🥇|медал medal
🎸|гитар guitar
🪕|домбр dombra
🥁|барабан drum
🎺|труб$ труба трубу trumpet
🎻|скрипк қобыз violin kobyz
🎤|микрофон microphone
🍎|яблок алма apple
🍞|хлеб нан$ bread
🍖|мясо мяса ет$ meat
🍗|куриц еда еды еду тамақ food meal
🍲|суп$ супа каша плов сорпа soup porridge stew
🧀|сыр$ сыра сыром cheese
🥛|молок сүт milk
🍯|мёд мед$ мёда бал$ honey
🥚|яйц жұмыртқа egg
🍰|торт пирог cake pie
🍬|конфет сладост кәмпит candy sweet
🍉|арбуз қарбыз watermelon
🍇|виноград жүзім grape
🥕|морков сәбіз carrot
🌽|кукуруз corn
🍄|гриб саңырауқұлақ mushroom
☕|кофе чай$ чая чаю шай$ coffee tea$
💧|вода воды воду воде су$ суды water$
🥤|напиток сок$ сока juice
🍷|вино вина қымыз wine
🌹|роза розу розы цветок цветы цветк гүл flower rose
🌳|дерев ағаш tree
🌰|орех жаңғақ nut$
🌾|пшениц зерн бидай wheat grain
🪨|камен камн тас$ тасты stone rock$
🔥|факел torch
💧|капл слез тамшы drop$
⭐|звезд жұлдыз star
🌙|месяц полумесяц crescent
☀️|солнц күн$ sun$
🌈|радуг кемпірқосақ rainbow
⚡|молни lightning
❄️|снежинк snowflake
🪙|монетк
🧺|корзин себет basket
👜|сумк дорба bag$
🧳|чемодан suitcase luggage
📦|короб ящик посылк қорап box package
🪣|ведр шелек bucket
🧹|метл сыпырғыш broom
🪜|лестниц саты ladder
⛓️|цеп шынжыр chain
🪢|верёвк веревк канат арқан rope
🔒|құлып lock$ padlock
🪞|зеркал айна mirror
👗|плать көйлек dress
🧥|пальто шуб шапан coat
👞|сапог ботин туфл етік boot shoe
🎩|шляп шапк бөрік қалпақ hat$
👓|очк көзілдірік glasses
🚗|машин автомобил авто$ көлік car$
🚌|автобус bus$
🚚|грузовик фур truck
🚜|трактор tractor
🚲|велосипед bicycle bike
🏍️|мотоцикл motorcycle
🚂|паровоз locomotive
✈️|самолёт самолет ұшақ plane airplane
🚁|вертолёт вертолет тікұшақ helicopter
🚀|ракет зымыран rocket
🛸|нло тарелк ufo
⛵|лодк парус қайық boat sail
🚢|корабл кеме ship
🏠|домик избушк хижин үйшік hut cottage cabin
🏰|башн мұнара tower
🌉|мост$ моста мосту көпір bridge
⛺|палатк шатёр шатер шатыр tent
🪑|стул орындық chair
🛏️|кроват төсек bed$
🪟|окн терезе window
🧱|стен$ стена стену стены қабырға wall
🪦|надгроб gravestone
💀|череп скелет бас сүйек skull skeleton
🕸️|паутин web$
🥚|яйцо
🪶|перо пера қауырсын feather
🦴|кост сүйек bone
🧲|магнит magnet
💡|ламп лампочк bulb
🔔|колокол қоңырау bell
🎭|маск mask
🖼️|картин сурет painting picture
🏳️|флаг знамя flag banner
📣|рупор megaphone
🧨|динамит dynamite
💣|бомб bomb
🪤|ловушк капкан қақпан trap
🕳️|яма яму ямы нора нору дыр шұңқыр hole pit$
🧵|нитк жіп thread
🧶|шерст жүн wool
🪵|бревн дрова отын log$ firewood
🛒|тележк cart
🏥|аптек
🎂|именинн
📰|газет gazette newspaper
✉️|конверт envelope
🧸|игрушк ойыншық toy
🪁|воздушный змей kite
🎣|удочк қармақ rod$
🪙|тиын
👛|кошел бумажник әмиян wallet purse
🏺|кувшин горшок құмыра jug$ pot$
☂️|зонт қолшатыр umbrella
📓|тетрад дәптер notebook
🎒|портфел рюкзак backpack
🌴|пальм palm$
🛶|плот$ плота плоту raft
"""
BIG = set('🏠🏰🌉⛺🌳🚢✈️🚀🛸🚂🚌🚚🚜🏥🧱')        # ставятся на задний план
MOUNTS = set('🐎🐪🐘🫏🐂🦄🐉🚗🚌🚚🚜🚲🏍️🚂✈️🚁🚀🛸⛵🚢')
STOP = set("""который которая которые которого когда тогда если было были была будет этот этого также только очень потом после перед около между через чтобы какой такой такая свой своя своего своей своих своим его её ее их них ним нему один одна одно однажды другой другая каждый каждая весь всё все всех всем
стал стала стали может могут надо нужно можно нельзя тоже ещё еще уже даже вдруг снова опять там тут здесь туда сюда куда откуда почему зачем потому поэтому более менее много мало несколько давно скоро сейчас теперь всегда никогда иногда наконец
that this these those with from have were been their there then than when what which while would could should about after before again once very just more most some such only also into over under your they them
you yours he him his she her hers its we us our their i me my mine not now at the a an and but or so then here is are was were be am do does did has had will can one two for of to in on by as if no yes all any every each old new
бір бұл сол осы және сен біз сіз үшін дейін кейін содан сонда бірақ өте тым ғана тағы енді қазір бүгін ертең кеше әрі немесе егер""".split())
PRONOUNS = set('он она они оно его её ее ему ей им ними него неё нее ней ним ol ол олар оны оған оның he she they him her his them it'.split())
ME = set('я мне меня мной мой моя мои мен маған мені менің i me my'.split())
YOU = set('ты тебя тебе тобой твой твоя твои твое твою сен сені саған сенің сенен you your'.split())      # герой от второго лица («Что если ты…»)
FEM_VERB = ('ла', 'лась')


def _table(src, flags=False):
    out = []
    for line in src.strip().splitlines():
        p = line.split('|')
        if len(p) < 2:
            continue
        out.append((p[0].strip(), p[1].strip() if flags else '', p[-1].split()))
    return out


def _en_emoji():
    """Английские названия эмодзи из Юникода: apple -> 🍎, bicycle -> 🚲 ..."""
    bad = {'FACE', 'SIGN', 'SYMBOL', 'BUTTON', 'WITH', 'AND', 'OF', 'MARK', 'HAND', 'PERSON', 'MAN', 'WOMAN', 'WOMANS', 'MANS', 'SQUARE', 'CIRCLE', 'HEART', 'ARROW', 'BLACK', 'WHITE', 'LARGE', 'SMALL', 'MEDIUM', 'HEAVY', 'BOX', 'NUMBER', 'LETTER', 'INPUT',
           'TYPE', 'TAG', 'KEYCAP', 'REGIONAL', 'INDICATOR', 'MODIFIER', 'FITZPATRICK', 'SKIN', 'TONE', 'UP', 'DOWN', 'LEFT', 'RIGHT', 'ON', 'OFF', 'TOP', 'BACK', 'END', 'SOON', 'CLOCK', 'OCLOCK', 'THIRTY', 'GLOBE', 'MOON', 'ONE', 'TWO', 'THREE'}
    d = {}
    rng = ((0x1F300, 0x1F321), (0x1F324, 0x1F393), (0x1F396, 0x1F397), (0x1F399, 0x1F39B), (0x1F39E, 0x1F3F0), (0x1F3F7, 0x1F4FD), (0x1F4FF, 0x1F53D), (0x1F5FA, 0x1F5FF), (0x1F680, 0x1F6C5), (0x1F6CB, 0x1F6D2), (0x1F6F3, 0x1F6FC),
           (0x1F90C, 0x1F93A), (0x1F93C, 0x1F945), (0x1F947, 0x1F9FF), (0x1FA70, 0x1FA7C), (0x1FA80, 0x1FA88), (0x1FA90, 0x1FAC5), (0x1FAD0, 0x1FADB))
    for lo, hi in rng:
        for cp in range(lo, hi + 1):
            try:
                nm = unicodedata.name(chr(cp))
            except ValueError:
                continue
            raw = nm.replace('-', ' ').split()
            tk = [t for t in raw if t not in bad]
            if not tk or len(tk) > 2 or len(raw) > 3 or 'FACE' in nm or 'HAND' in nm or 'CLOCK' in nm or 'MOON SYMBOL' in nm:
                continue
            e = chr(cp)
            for key in {tk[-1].lower(), ''.join(tk).lower()}:
                if len(key) >= 3 and key not in STOP:
                    d.setdefault(key, e)
    return d


class Lex:
    """Индекс основ: слово -> [(категория, ключ, флаги)]."""

    def __init__(self, custom=None):
        self.ix = {}
        for cat, src, fl in (('role', ROLES, False), ('animal', ANIMALS, False), ('place', PLACES, False), ('time', TIMES, False), ('weather', WEATHER, False), ('act', ACTIONS, True), ('fx', FXWORDS, False), ('obj', OBJECTS, False)):
            for key, flags, stems in _table(src, fl):
                for st in stems:
                    exact = st.endswith('$')
                    st = st.rstrip('$').lower().replace('ё', 'е')
                    self.ix.setdefault(st, []).append((cat, key, flags, exact))
        for name, ent in (custom or {}).items():      # свои предметы-рецепты
            for st in str(ent.get('stems', '')).split():
                self.ix.setdefault(st.rstrip('$').lower().replace('ё', 'е'), []).append(('obj', 'shape:' + name, '', st.endswith('$')))
        self.en = _en_emoji()

    def find(self, word):
        w = word.lower().replace('ё', 'е')
        if w in STOP or len(w) < 2:
            return []
        for n in range(len(w), 1, -1):
            hit = self.ix.get(w[:n])
            if not hit:
                continue
            tail = len(w) - n
            if w.isascii():
                ok = tail == 0 or (w[n:] in ('s', 'es', 'ed', 'ing', 'er', 'd') if n <= 4 else tail <= 3)
                res = [(c, k, f) for c, k, f, ex in hit if (tail == 0 if ex else ok)]
            else:
                lim = 2 if n <= 3 else 5 if n == 4 else 8
                res = [(c, k, f) for c, k, f, ex in hit if (tail == 0 if ex else tail <= lim)]
            if res:
                return res
        if w.isascii() and len(w) >= 3:
            for cand in (w, w[:-1] if w.endswith('s') else None, w[:-2] if w.endswith('es') else None):
                if cand and cand in self.en:
                    return [('obj', self.en[cand], '')]
        return []
