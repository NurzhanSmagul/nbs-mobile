# -*- coding: utf-8 -*-
"""Ниши на казахском и английском (49, 50, 60). Герои подставляются только в именительном падеже."""
from toon_texts import NICHE

KK_PL = ['Орманда', 'Далада', 'Тауда', 'Ауылда', 'Өзен жағасында']
KK_SMALL = ['қоян', 'тышқан', 'кірпі', 'тасбақа', 'ешкі', 'қой', 'үйрек', 'бақа']
KK_BIG = ['қасқыр', 'арыстан', 'аю', 'түлкі', 'жолбарыс', 'жылан']
KK_MID = ['ит', 'мысық', 'есек', 'қарға', 'қаз', 'әтеш', 'түйе']
_KK = [('{A} мен {B}: кім күшті?', """{PL} күшті {B} өмір сүрді. Бәрі одан қорықты.
Бір күні {A} {B} алдына келді.
{B} айқайлады: — Мен сені жеймін!
{A} айтты: — Тоқта. Өзенде сенен күшті аң бар.
{B} ашуланып, өзенге жүгірді.
{B} суға қарады. Суда өз бейнесін көрді.
{B} суға секірді де, құлады.
{A} күліп, қашып кетті.
{M}""", ['Ақыл күштен күшті.', 'Күшті әрдайым жеңе бермейді.', 'Ашу — дұшпан, ақыл — дос.']),
       ('{A} мен {B}: жарыс', """{B} әрдайым мақтанды: — Мен ең жылдаммын!
{A} айтты: — Жарысайық. Кім өзенге бірінші жетеді?
{B} күлді де, жүгірді.
{B} тез шаршады. Ол ағаш түбінде ұйықтап қалды.
{A} баяу жүрді, бірақ тоқтамады.
{A} өзенге бірінші келді.
{B} оянды да, жылады.
{M}""", ['Мақтаншақ жеңіледі, табанды жеңеді.', 'Асықпаған арбамен қоянға жетеді.', 'Жылдам емес, шыдамды жеңеді.']),
       ('Дос қиын күнде танылады', """{PL} {A} мен {B} дос болды. Олар бірге ойнады.
Бір күні {A} шұңқырға құлады.
{A} айқайлады: — Көмектес!
{B} қорқып, қашып кетті.
Сол кезде {C} келді. {C} оған көмектесті.
Кешке {B} қайтып келді.
{A} айтты: — Дос қиын күнде танылады.
{A} мен {C} бірге үйге кетті.
{M}""", ['Нағыз дос қиын кезде келеді.', 'Досыңды қуанышта емес, қиындықта тани.']),
       ('Сараң {B} мен {A}', """{PL} сараң {B} өмір сүрді. Оның алтыны көп болды.
Бір күні аш {A} келді.
{A} сұрады: — Маған нан бер.
{B} айқайлады: — Кет!
Түнде ұры келді. Ұры алтынды алып кетті.
Таңертең {B} отырып жылады.
{A} келіп, оған нан берді.
{B} түсінді: {M}""", ['мейірім алтыннан қымбат.', 'сараң адам жалғыз қалады.', 'бөлісе білген адам ғана бай.']),
       ('{B} нанды қалай бөлді', """{PL} {A} мен {C} бір нан тапты.
{A} айқайлады: — Бұл менікі!
{C} айқайлады: — Жоқ, менікі!
Сол кезде қу {B} келді.
{B} айтты: — Мен бөліп беремін.
{B} нанды алды да, қашып кетті.
{A} мен {C} отырып жылады.
{M}""", ['Ұрысқан екеу — ұтылған екеу.', 'Екеуі таласса, үшіншісі алады.', 'Сараңдық екеуін де аш қалдырды.']),
       ('{A} мен {B} қыста', """Жазда {A} көп жұмыс істеді. Ол астық жинады.
{B} күні бойы ән айтты, биледі.
{B} күлді: — Неге жұмыс істейсің?
Қыс келді. Қар жауды.
{B} тоңды. Ол аш болды.
{B} {A} үйіне келіп, жылады.
{A} оған нан берді.
{A} айтты: — Көктемде бірге жұмыс істейміз.
{M}""", ['Жазда еңбек еткен қыста тоқ болады.', 'Еңбек етсең — емерсің.', 'Жалқаулық жазда тәтті, қыста ащы.'])]


def _kk(i):
    n = len(_KK)
    t, x, mor = _KK[i % n]
    k = i // n
    a, b, c = KK_SMALL[(k + i) % 8], KK_BIG[(k * 2 + i) % 6], KK_MID[(k * 3 + i) % 7]
    d = {'A': a, 'B': b, 'C': c, 'PL': KK_PL[(k + i * 2) % 5], 'M': mor[k % len(mor)]}
    for key, v in d.items():
        t, x = t.replace('{%s}' % key, v), x.replace('{%s}' % key, v)
    lines = [ln[:1].upper() + ln[1:] for ln in x.splitlines()]
    return t[:1].upper() + t[1:], '\n'.join(lines)


NICHE[49] = _kk

_KKJ = [('Ауылдағы қонақ', """Ауылға қаладан қонақ келді.
Қонақ {AN} қарап, сұрады: — Бұл не?
{EL} айтты: — Бұл {AN0}. Ол сүт береді.
Қонақ таңғалды: — Сүт дүкеннен шықпай ма?
{EL} күлді. Балалар да күлді.
Қонақ сүт сауып көрді. {AN0} оны тепті.
Қонақ құлады да, өзі күлді."""),
        ('Мұғалім мен оқушы', """Мектепте мұғалім оқушыға қарады.
Мұғалім сұрады: — Үй жұмысың қайда?
Оқушы айтты: — Оны {P1} жеп қойды.
Мұғалім айтты: — Сенде {P1} жоқ қой.
Оқушы ойланды: — Онда {P2} жеді!
Мұғалім күлді: — Ертең {P2} екеуің бірге кел.
Оқушы қорқып, үйге қашты."""),
        ('Алдар мен сараң бай', """Қыста Алдар ескі тонмен далада жүрді.
Сараң бай жаңа тонмен атқа мініп келе жатты.
Бай күлді: — Тоңдың ба?
Алдар айтты: — Жоқ. Менің тоным сиқырлы.
Бай атын да, жаңа тонын да берді.
Алдар атқа мініп, шауып кетті.
Бай тоңып, жылады."""),
        ('Нан әкел', """Үйде әйел тамақ пісірді.
Әйел айтты: — Дүкенге барып, нан әкел.
Күйеуі ақша алып, кетіп қалды.
Бір сағаттан соң ол үйге келді.
Қолында {OB} болды.
Әйел сұрады: — Нан қайда?
Күйеуі ойланды да, қайтадан дүкенге кетті.
Әйел күліп, тамақты нансыз жеді."""),
        ('Дәрігер мен науқас', """Ауруханада дәрігер науқасқа қарады.
Дәрігер сұрады: — Қай жерің ауырады?
Науқас айтты: — Бәрі ауырады. Қол да, аяқ та, бас та.
Науқас саусағымен көрсетті.
Дәрігер ойланды. Ол саусаққа қарады.
Дәрігер айтты: — Сенің саусағың ауырады.
Науқас таңғалды. Дәрігер күлді."""),
        ('Жұмысқа кешіктім', """Таңертең жұмысшы кеңсеге жүгірді.
Бастық есік алдында тұрды.
Бастық сұрады: — Неге кешіктің?
Жұмысшы айтты: — Түсімде жұмыста жүр екенмін.
Бастық сұрады: — Содан соң?
Жұмысшы айтты: — Өзімді оятқым келмеді.
Бәрі күлді. Бастық та күлді.""")]
_KK_AN = [('сиырға', 'сиыр'), ('ешкіге', 'ешкі'), ('түйеге', 'түйе'), ('қойға', 'қой')]
_KK_EL = ['Шал', 'Кемпір', 'Қойшы', 'Ата']
_KK_PET = ['ит', 'мысық', 'ешкі', 'сиыр', 'есек', 'қаз', 'қарға', 'түйе']
_KK_OB = ['доп', 'велосипед', 'қолшатыр', 'торт', 'қарбыз', 'айна', 'шам', 'кітап']
_KK_PRE = ['', 'Жаз еді.', 'Қыс еді. Қар жауып тұрды.', 'Таңертең ерте еді.', 'Кеш батты.', 'Жаңбыр жауып тұрды.', 'Күз еді.', 'Көктем еді.', 'Жұма күні еді.', 'Күн ыстық болды.', 'Жел соғып тұрды.', 'Дүйсенбі еді.']


def _kkj(i):
    n = len(_KKJ)
    t, x = _KKJ[i % n]
    k = i // n
    an = _KK_AN[(k + i) % 4]
    d = {'AN': an[0], 'AN0': an[1], 'EL': _KK_EL[(k // 4 + i) % 4], 'P1': _KK_PET[(k + i) % 8], 'P2': _KK_PET[(k * 3 + i + 2) % 8], 'OB': _KK_OB[(k + i) % 8]}
    if d['P1'] == d['P2']:
        return '', ''
    for key, v in d.items():
        x = x.replace('{%s}' % key, v)
    pre = _KK_PRE[(k // 2 + i) % len(_KK_PRE)]
    return t, (pre + '\n' if pre else '') + x


NICHE[60] = _kkj

EN_PL = ['In the forest', 'In the mountains', 'In the village', 'In the field', 'In the jungle', 'By the river']
EN_SMALL = ['rabbit', 'mouse', 'hedgehog', 'turtle', 'goat', 'sheep', 'duck', 'frog', 'squirrel']
EN_BIG = ['wolf', 'lion', 'bear', 'fox', 'tiger', 'snake']
EN_MID = ['dog', 'cat', 'donkey', 'crow', 'owl', 'monkey', 'horse']
_EN = [('The {A} and the {B}', """{PL} lived a strong {B}. Everyone was afraid of the {B}.
One day the {B} caught the little {A}.
"I will eat you!" shouted the {B}.
"Wait," said the {A}. "A stronger beast lives by the river."
The {B} got angry and ran to the river.
The {B} looked at the water and saw its own face.
The {B} jumped into the water and fell.
The {A} laughed and ran away.
{M}""", ['Brains are stronger than muscles.', 'The strong do not always win.', 'Anger makes you lose.']),
       ('The {A} wins the race', """The {B} always laughed at the {A}.
"You are so slow!" said the {B}.
"Let us run to the river," said the {A}.
The {B} ran fast and soon got tired.
The {B} sat under a tree and fell asleep.
The {A} walked slowly but did not stop.
The {A} came to the river first.
The {B} woke up and cried.
{M}""", ['Slow and steady wins the race.', 'Do not boast before you win.', 'Never give up.']),
       ('A friend in need', """{PL} the {A} and the {B} were friends. They played together.
One day the {A} fell into the river.
"Help!" shouted the {A}.
The {B} was scared and ran away.
Then the {C} came. The {C} jumped into the water and saved the {A}.
In the evening the {B} came back.
"Go away," said the {A}. "A friend in need is a friend indeed."
The {A} hugged the {C}.
{M}""", ['A real friend comes when it is hard.', 'You know a friend in trouble.']),
       ('The greedy {B}', """{PL} lived a greedy {B}. The {B} had a lot of gold.
One day a hungry {A} came.
"Give me some bread," asked the {A}.
"Go away!" shouted the {B}.
At night a thief came and took all the gold.
In the morning the {B} sat and cried.
The {A} came and gave the {B} some bread.
The {B} understood: {M}""", ['kindness is better than gold.', 'a greedy one is always alone.', 'you are rich when you share.']),
       ('How the {B} shared the cheese', """{PL} the {A} and the {C} found some cheese.
"It is mine!" shouted the {A}.
"No, it is mine!" shouted the {C}.
Then the clever {B} came.
"I will help you share it," said the {B}.
The {B} took the cheese and ran away.
The {A} and the {C} sat and cried.
{M}""", ['When two fight, the third one wins.', 'Greed left them both hungry.', 'Do not fight. Share.']),
       ('The {A} and the {B} in winter', """In summer the {A} worked a lot and gathered grain.
The {B} sang and danced all day.
"Why do you work?" laughed the {B}.
Winter came. It was snowing.
The {B} was cold and hungry.
The {B} came to the {A} and cried.
The {A} gave the {B} some bread.
"In spring we will work together," said the {A}.
{M}""", ['Work in summer, eat in winter.', 'Lazy summer, hungry winter.', 'Hard work feeds you.'])]


def _en(i):
    n = len(_EN)
    t, x, mor = _EN[i % n]
    k = i // n
    d = {'A': EN_SMALL[(k + i) % 9], 'B': EN_BIG[(k * 2 + i) % 6], 'C': EN_MID[(k * 3 + i) % 7], 'PL': EN_PL[(k + i * 2) % 6], 'M': mor[k % len(mor)]}
    for key, v in d.items():
        t, x = t.replace('{%s}' % key, v), x.replace('{%s}' % key, v)
    return t, x


NICHE[50] = _en
