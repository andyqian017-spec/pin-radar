"""Chinese lines: wrong numbers and doubtful ones are dropped, the time limit holds."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'packages/radar'))
import translate as tr  # noqa: E402

ASK = {'zh_headline': 'head', 'zh_text': 'text', 'zh_check': 'check'}


class Fake:
    def __init__(self, answers, sure=0.9):
        self.answers, self.sure, self.asked = answers, sure, []

    def chat(self, system, user, tokens, probs):
        self.asked.append(user)
        return {'message': {'content': next((v for k, v in self.answers.items() if k in user), '没有')}}

    def choose(self, system, user, allowed):
        return {'Y': self.sure}


class TranslateTests(unittest.TestCase):
    def test_numbers_must_survive(self):
        good = [('Japan raises spending to $10.25bn', '日本将开支增至102.5亿美元'), ('Hack exposes data of 860K people', '黑客攻击泄露约86万人数据'), ('Storms leave 200,000 without power', '风暴致20万人断电'),
                ('Two men found dead', '两名男子被发现死亡'), ('Tariff of 100% on coal', '对煤炭征收100%关税'), ('Dozens killed in Peru', '秘鲁数十人遇难'), ('Fee breach hits 17.45M accounts', '1745万账户受影响'),
                ('Russia may have lost more than 700,000 troops', '俄罗斯可能损失了70多万名士兵'),
                ('Seven killed, 60 wounded in strike', '袭击致七人死亡、六十人受伤'), ('Flood toll hits 230', '洪水死亡人数达两百三十人')]
        bad = [('Japan raises spending to $10.25bn', '日本将开支增至125亿美元'), ('Countries paid $680bn extra', '各国多支付680亿美元'), ('Two men found dead', '男子被发现死亡'), ('Bomb kills 27', 'Bomb kills 27'),
               ('Bomb kills 27 people at a funeral', '爆炸致27人死亡（注：原文如此）')]
        self.assertEqual([tr.faithful(*x) for x in good], [True] * len(good))
        self.assertEqual([tr.faithful(*x) for x in bad], [False] * len(bad))

    def test_names_come_from_the_list(self):
        self.assertIn('Kataib Hezbollah = 真主党旅', tr.names('Explosions rock Kataib Hezbollah base'))
        self.assertNotIn('ICE', tr.names('Police and PRICE rises'))

    def test_cut_sentences_are_left_out(self):
        self.assertEqual(tr.whole('The court ruled on Friday that the sale must stop. Meta said it would app…'), 'The court ruled on Friday that the sale must stop.')
        self.assertEqual(tr.whole('Researchers uncovered a detailed record of five hacking cam…'), '')

    def test_doubtful_translation_is_dropped_and_not_asked_again(self):
        events = [{'title': 'Court stops sale of glasses', 'summary': '', 'parts': []}]
        book, model = {}, Fake({'Court': '法院叫停眼镜销售'}, sure=0.3)
        for _ in range(2):
            tr.fill(tr.Translator(model, ASK), events, book, str.lower, '2026-12-25', lambda: 100)
        self.assertEqual((book['zh']['court stops sale of glasses']['t'], len(model.asked)), ('', 1))

    def test_unsure_headline_is_tried_again_with_the_article(self):
        model = Fake({'First lines': '法院叫停眼镜销售', 'Headline': '法院停止眼镜'})
        model.choose = lambda system, user, allowed: {'Y': 0.9 if '叫停' in user else 0.5}
        self.assertEqual(tr.Translator(model, ASK).headline('Court stops sale of glasses', 'The court ruled on Friday that the sale must stop.'), '法院叫停眼镜销售')
        self.assertEqual(tr.Translator(model, ASK).headline('Court stops sale of glasses'), '法院停止眼镜')

    def test_redoing_a_line_never_loses_it(self):
        book = {'zh': {'court stops sale of glasses': {'t': '法院叫停眼镜销售', 's': '', 'day': '2026-12-24'}}}
        model = Fake({'Court': '法院停止眼镜'})
        model.choose = lambda system, user, allowed: {'Y': 0.1}
        tr.fill(tr.Translator(model, ASK), [{'title': 'Court stops sale of glasses', 'summary': '', 'parts': []}], book, str.lower, '2026-12-25', lambda: 100)
        self.assertEqual(book['zh']['court stops sale of glasses']['t'], '法院叫停眼镜销售')

    def test_headlines_dropped_by_an_older_version_are_tried_again(self):
        book = {'zh': {'court stops sale of glasses': {'t': '', 's': '', 'day': '2026-12-24'}}}
        tr.fill(tr.Translator(Fake({'Court': '法院叫停眼镜销售'}), ASK), [{'title': 'Court stops sale of glasses', 'summary': '', 'parts': []}], book, str.lower, '2026-12-25', lambda: 100)
        self.assertEqual(book['zh']['court stops sale of glasses']['t'], '法院叫停眼镜销售')

    def test_chinese_headlines_are_left_alone(self):
        book = {}
        tr.fill(tr.Translator(Fake({}), ASK), [{'title': '【世界进行时】2026年12月25日', 'summary': '', 'parts': []}], book, str.lower, '2026-12-25', lambda: 100)
        self.assertEqual(book['zh'], {})

    def test_day_pages_get_chinese_too(self):
        book = {}
        tr.fill(tr.Translator(Fake({'Court': '法院叫停眼镜销售'}), ASK), [], book, str.lower, '2026-12-25', lambda: 100, ['Court stops sale'])
        self.assertEqual(book['zh']['court stops sale']['t'], '法院叫停眼镜销售')

    def test_stops_when_time_is_up(self):
        events = [{'title': f'Court stops sale {w}', 'summary': '', 'parts': []} for w in 'abcdef']
        clock = iter([50, 20, -1, -1, -1, -1, -1])
        book = {}
        tr.fill(tr.Translator(Fake({'Court': '法院叫停眼镜销售'}), ASK), events, book, str.lower, '2026-12-25', lambda: next(clock))
        self.assertEqual(len(book['zh']), 2)


if __name__ == '__main__':
    unittest.main()
