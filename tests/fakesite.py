"""A tiny made-up competition in the same HTML as the results site. All names are invented."""
import os

PEOPLE = [  # bib, name, skater id, category, age class
    (1, "ALPHA&nbsp;Asha", 901, "JUNIOR E GIRLS", "A09"), (2, "BRAVO&nbsp;Bela", 902, "JUNIOR E GIRLS", "A10"),
    (3, "CHARLIE&nbsp;Chand", 903, "JUNIOR E GIRLS", "A09"), (4, "-&nbsp;Dia", 904, "JUNIOR E GIRLS", "A10"),
    (5, "ECHO&nbsp;Eshan", 905, "MEN", "A24"), (6, "FOXTROT&nbsp;Farid", 906, "MEN", "A18"),
    (7, "GOLF&nbsp;Gopal", 907, "MEN", ""),
]
CATS = {"JUNIOR E GIRLS": (1, 11), "MEN": (2, 107)}
WHO = {p[2]: p for p in PEOPLE}
# number, heat, category, round, distance, distance no, [(place, qualified, lane, skater, time)]
RACES = [
    (1, 1, "JUNIOR E GIRLS", "HEATS", 500, 1, [("1", "F", 2, 901, "55.100"), ("2", "FB", 1, 902, "58.200")]),
    (2, 2, "JUNIOR E GIRLS", "HEATS", 500, 1, [("1", "F", 1, 903, "54.000"), ("-", "", 2, 904, "NT&nbsp;<small>penalty S8&nbsp;</small>")]),
    (3, 1, "MEN", "HEATS", 1000, 1, [("1", "F", 3, 905, "1:35.000"), ("2", "F", 1, 906, "1:36.000"), ("-", "", 2, 907, "NT&nbsp;<small>no start&nbsp;</small>")]),
    (4, 1, "JUNIOR E GIRLS", "FINAL B", 500, 1, [("1", "", 1, 902, "57.000")]),
    (5, 1, "JUNIOR E GIRLS", "FINAL A", 500, 1, [("1", "", 2, 901, "53.000"), ("2", "", 1, 903, "53.500")]),
    (6, 1, "MEN", "FINAL", 1000, 1, [("1", "", 1, 906, "1:33.000"), ("2", "", 2, 905, "1:34.000")]),
]


def wrap(body):
    menu = "".join(f"<a href='index.php?saison=21&comp=7&cat={a}&categ={b}&m=1'>{n}</a>" for n, (a, b) in CATS.items())
    return f"<html><body>{menu}<div id=\"mitte\">{body}</div></body></html>"


def name_cell(sid):
    link = f"<a href='index.php?comp=7&skaterid={sid}&m=12&saison=21'>{WHO[sid][1]}</a>"
    return f"<td><span class='sklive-full'>{link}</span>\n<span class='sklive-short'>{link}</span></td>"


def home(start="26.12.", end="29.12.2026"):
    return wrap(f"""<table><tr class='event-row-wrapper'><td><a><img src='images/flags/ind.gif'></a></td>
    <td><a class='event-title' href='index.php?comp=7&m=0&saison=21'>{start} - {end}, Test Cup, IND Live Stream</a></td></tr></table>""")


def participants():
    out, last = "", None
    for bib, _, sid, cat, age in PEOPLE:
        if cat != last:
            out += f"<tr><td colspan='8'><strong>{cat}</strong></td></tr>"
            last = cat
        out += f"<tr><td>(1)</td><td>1.</td><td>{bib}.</td>{name_cell(sid)}<td>IND</td><td></td><td><small>{age}</small></td><td>X</td></tr>"
    return wrap(f"<table>{out}</table>")


def schedule():
    def row(time, races, what, dist="", rnd=""):
        return f"<tr><td>{time}</td><td><a><u>{races}</u></a></td><td>{what}</td><td>{dist}</td><td>{rnd}</td><td></td><td></td></tr>"
    return wrap("<table><tr><td></td><td></td><td>1 .  D A Y</td><td colspan=4>Saturday, 26th of December, 2026</td></tr>"
                + row("11:00", "1 - 2", "JUNIOR E GIRLS", "500m&nbsp;<small>(1)</small>", "2 x HEATS")
                + row("", "3", "MEN", "1000m", "1 x HEATS") + row("", "", "Ice Resurface (Track)")
                + row("11:40", "4", "JUNIOR E GIRLS", "500m", "FINAL B") + row("", "5", "JUNIOR E GIRLS", "500m", "FINAL A")
                + row("", "6", "MEN", "1000m", "FINAL") + "</table>")


def category(name, races=RACES, posted=99, finished=99, lanes=None):
    """The page when races up to `posted` are listed and up to `finished` have results."""
    out, last = "<table><tbody><tr><td colspan='10'>1. Distance</td></tr>", None
    for number, heat, cat, rnd, dist, _, rows in races:
        if cat != name or number > posted:
            continue
        if rnd != last:
            out += f"<tr><td colspan='10'><b>{cat}&nbsp;&nbsp;{rnd}&nbsp;&nbsp;{dist} m</b>&nbsp;&nbsp;&nbsp;Qualifiers: Q=1</td></tr>"
            last = rnd
        out += (f"<tr class='sklive-large'><td colspan='10'>RACE:&nbsp;{number}&nbsp;&nbsp;&nbsp;HEAT:&nbsp;{heat}&nbsp;"
                "<a href='#'>Race/ Splits</a></td>\n</tr>")
        for place, qual, lane, sid, time in rows:
            lane = (lanes or {}).get((number, sid), lane)
            if number > finished:
                place, qual, time = "-", "", "seeded&nbsp;<small>&nbsp;</small>"
            span = " colspan='2'" if time.startswith(("NT", "seeded")) else ""
            speed = "" if span else "<td><small>30.0</small></td>"
            out += (f"<tr><td align=center>{place}</td><td><small>{qual}</small></td><td align=center>({lane})</td>"
                    f"<td align=right>{WHO[sid][0]}.&nbsp;</td>{name_cell(sid)}<td>IND</td><td></td>"
                    f"<td{span}>{time}</td>{speed}<td><small>{WHO[sid][4]}</small></td></tr>")
    return wrap(out + "</tbody></table>")


def save(folder):
    os.makedirs(os.path.join(folder, "7"))
    pages = {"home": home(), "schedule": schedule(), "participants": participants(),
             **{f"cat_{a}": category(n) for n, (a, _) in CATS.items()}}
    for name, html in pages.items():
        with open(os.path.join(folder, "7", f"{name}.html"), "w", encoding="utf-8") as f:
            f.write(html)


class FakeSource:
    def __init__(self):
        self.posted, self.finished, self.lanes, self.broken = 0, 0, {}, False

    def _page(self, html):
        if self.broken:
            from bladebuzz.source import SiteError
            raise SiteError("down")
        return html

    def home(self): return self._page(home())
    def schedule(self, *a): return self._page(schedule())
    def participants(self, *a): return self._page(participants())
    def live(self, *a): return self._page(wrap(""))

    def category(self, comp, season, cat, categ):
        name = next(n for n, (a, _) in CATS.items() if a == cat)
        return self._page(category(name, posted=self.posted, finished=self.finished, lanes=self.lanes))
