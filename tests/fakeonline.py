"""A made-up competition in the same HTML as shorttrackonline.info. All names are invented."""

ROW = "<tr bgcolor=#F1F4F8><td class='r'>{time}</td><td></td><td></td><td colspan=2>{label}</td><td><a href='qualification.php?comp=9'>{count}</a></td><td></td><td></td></tr>"
PAUSE = "<tr><td>{time}</td><td></td><td></td><td></td><td>{label}</td><td></td><td></td><td></td></tr>"
SKATERS = {11: ("21", "Asha ALPHA"), 12: ("22", "Bela BRAVO"), 13: ("23", "Chand CHARLIE")}


def link(cat, round_, text):
    return f"<a href=\"compresult.php?comp=9&cat={cat}&dist=4&round={round_}&g1=1&g2=1&reload=999999999&template=\">{text}</a>"


def home():
    return ("<select><option value=''>- Select</option><option value='?comp=9'>Test Cup Utrecht, Netherlands, 30-31 Dec 2026</option>"
            "<option value='?comp=8'>Old Cup Gent, Belgium, 31 Mar-1 Apr 2007</option></select>")


def program(posted):
    first = link(1, 3, "Group A 500 meter, Semi Final") if posted >= 1 else "Group A 500 meter, Semi Final"
    second = link(1, 5, "Group A 500 meter, Final") if posted >= 3 else "Group A 500 meter, Final"
    return ("<p>COMPETITION PROGRAM</p><h3>Wednesday, 30 December 2026</h3><table class='race'>"
            + PAUSE.format(time="9:00", label="Registration")
            + ROW.format(time="11:00", label=first, count="2 Races") + PAUSE.format(time="", label="Ice Res (Track)")
            + ROW.format(time="", label="- Distance Classification Group A 500 meter", count="")
            + ROW.format(time="11:40", label=second, count="1 Race") + "</table>")


def competitors():
    rows = "".join(f"<tr><td>1.</td><td>{bib}</td><td></td><td><a href='http://x/skaterbio.php?id={i}'>{name}</a></td><td>X</td><td></td></tr>"
                   for i, (bib, name) in SKATERS.items())
    return f"<p>LIST OF COMPETITORS</p><h3>Group A</h3><table>{rows}</table><h3>Group A long</h3><table>{rows}</table>"


def race(number, heat, rows, group=1):
    out = (f"<table class='race'><tr><th colspan=8>&nbsp;Race {number}, Group {group} &nbsp; ({heat} of 2)</th></tr>"
           "<tr class='legend'><td>Finish</td><td>StartPos.</td><td colspan=2>Nr.</td><td>Name</td><td></td><td>Affil</td><td>Time</td><td>Points</td><td>Qualification</td></tr>")
    for place, lane, sid, time, q in rows:
        bib, name = SKATERS[sid]
        out += (f"<tr><td>{place}</td><td>{lane}</td><td>{bib}</td><td>&nbsp;</td><td colspan=2><a href='http://x/skaterbio.php?id={sid}&template='>{name}</a></td>"
                f"<td>X</td><td>{time}</td><td></td><td>{q}</td></tr>")
    return out + "</table>"


def semi(done):
    one = [("1.", "2", 11, "45.100", "Q"), ("", "1", 12, "PEN", "&nbsp;")] if done else [("", "2", 11, "", "&nbsp;"), ("", "1", 12, "", "&nbsp;")]
    return ("<table><tr><td class='racehead'>Semi Final 500 meter Group A</td></tr></table>2 Races (the best skater of each race qualifies for the Final, total 2 skaters)"
            + race(1, 1, one) + race(2, 2, [("", "1", 13, "", "&nbsp;")]))


class FakeOnline:
    def __init__(self):
        self.posted, self.done, self.reads = 0, False, 0

    def home(self): return home()
    def program(self, comp): return program(self.posted)
    def participants(self, comp): return competitors()

    def round(self, href):
        self.reads += 1
        return semi(self.done)
