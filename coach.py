# -*- coding: utf-8 -*-
"""
Verbal coach: turns the engine analysis of a game into an explanation in plain words,
the way a chess coach would talk about it. Works offline - no AI service needed.

It looks at the engine's best lines and recognises concrete tactical ideas
(forks, pins, skewers, discovered attacks, hanging pieces, mates, winning material),
opening habits (moving the same piece again and again, undeveloped pieces, late castling)
and king safety (pawn moves in front of the castled king).
"""
import re
import chess

def L(x):
    """Keep chess notation left-to-right inside Hebrew text (Unicode isolate)."""
    return "\u2066" + str(x) + "\u2069"

VAL = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 100}

TXT = {
"he": {
 "piece": {chess.PAWN: "הרגלי", chess.KNIGHT: "הפרש", chess.BISHOP: "הרץ", chess.ROOK: "הצריח", chess.QUEEN: "המלכה", chess.KING: "המלך"},
 "piece_a": {chess.PAWN: "רגלי", chess.KNIGHT: "פרש", chess.BISHOP: "רץ", chess.ROOK: "צריח", chess.QUEEN: "מלכה", chess.KING: "מלך"},
 "your": "שלך", "his": "של היריב",
 "fork": "{p} ב־{sq} {attacks} בבת אחת את {t1} ואת {t2} (מזלג)",
 "check_rep": "השח מכריח את היריב לבחור, ולכל תשובה יש מחיר: {opts}",
 "check_rep_some": "אחרי השח: {opts}",
 "cr_take": "אם {r}, אז {c} {takes} את {t} ב־{tsq}",
 "cr_castle": "אם {r}, המלך שלו זז ומאבד את ההצרחה",
 "cr_best": "התשובה הכי טובה שלו היא {r}",
 "check_hit": "{p} ב־{sq} {gives} שח, ובאותו זמן {attacks} את {t1} ב־{tsq} שאין {lo} הגנה. היריב חייב לטפל קודם בשח, ולא תמיד יוכל להציל גם את {t2}",
 "check_hit_opp": "{p} ב־{sq} {gives} שח, ובאותו זמן {attacks} את {t1} ב־{tsq} שאין {lo} הגנה. אתה חייב לטפל קודם בשח, ולא תמיד תוכל להציל גם את {t2}",
 "pin_abs": "{p} ב־{sq} {pins} את {t1} ב־{tsq} למלך, ו{he1} לא {can1} לזוז",
 "pin_rel": "{p} ב־{sq} {pins} את {t1} ב־{tsq}: אם {he1} {moves1}, {t2} שמאחורי{suf1} {falls2}",
 "skewer": "{p} ב־{sq} {attacks} את {t1} ב־{tsq}, וכש{he1} {runs1}, {t2} שמאחורי{suf1} {falls2}",
 "discovered": "המהלך פותח קו: {a} ב־{asq} {attacks} עכשיו את {t} ב־{tsq} (התקפה מגולה)",
 "tempo": "{p} {attacks} את {t1} ב־{tsq}, ו{he1} {must1} לזוז, כך שמרוויחים זמן",
 "no_recap": "ולמה אי אפשר להחזיר? אחרי {r} בא {om}: התקפה מגולה, ו{t} ב־{sq} נופל{fe}",
 "no_recap2": "ולמה אי אפשר להחזיר? אחרי {r} נפתח קו, ובא {om}: {t} ב־{sq} נופל{fe}",
 "no_recap3": "ולמה אי אפשר להחזיר? אחרי {r} בא {om}, ו{t} ב־{sq} נופל{fe}",
 "ep": "זו הכאה דרך הילוכו (אן פסאן): הרגלי של היריב קפץ שתי משבצות ועבר ליד הרגלי שלך, ומותר לקחת אותו כאילו זז רק משבצת אחת. אפשר לעשות את זה רק מיד, במהלך הבא",
 "hung_big": "{t} שלך נשאר{fe} במקום שבו {cap} של היריב {takes} אות{obj}. גם כשהמצב כבר קשה, לא לתת כלי כזה בחינם",
 "rook7": "{p} חודר לשורה השביעית ותוקף את הרגלים מאחור, שם אין להם הגנה",
 "king_hunt": "המלך שלך נחשף ונכנס לרשת של שחים: הכלים של היריב עובדים יחד נגדו, ולפני מהלך כזה לבדוק אילו שחים היריב מקבל",
 "king_active": "בסיום המלך הוא כלי לוחם: עדיף לקדם אותו למרכז ולכיוון הרגלים, לא להשאיר אותו מאחור",
 "rook_active": "בסיום צריחים הצריח צריך להיות פעיל: לתקוף רגלים של היריב או לחסום את המלך שלו, ולא לשבת בהגנה",
 "rook_behind": "בסיום צריחים, הצריח הכי חזק מאחורי הרגלי החופשי: הוא דוחף אותו קדימה ושומר עליו לאורך כל הדרך",
 "promo_lost": "משבצת ההכתרה {sq} שמורה על ידי {p} ב־{from_}, אז הכלי החדש נלקח מיד. לפני שמכתירים, לבדוק מי שומר על המשבצת",
 "trade": "{p} {takes} את {t1} ב־{tsq} {trades}",
 "backrank": "מט בשורה האחרונה: הרגלים של המלך חוסמים לו את הבריחה",
 "sum_win_errs": "היריב עשה {n} טעויות גדולות{moves}, וידעת לנצל אותן.",
 "sum_win_errs_1": "היריב עשה טעות גדולה אחת{moves}, וידעת לנצל אותה.",
 "sum_finish_mate": "סיימת במט: {san}.",
 "sum_faster_mate": "היו גם מטים מהירים יותר: {lst}. כשהמלך של היריב חשוף, כדאי לבדוק קודם את כל השחים, ולא רק את הראשון שרואים.",
 "fm_item": "ב־{san} היה מט ב־{k} ({line})",
 "self_block": "המהלך חוסם קו הגנה: {p} ב־{sq} {stands} בין {d} ב־{dsq} לבין {x}, ולכן {x} נשאר בלי שמירה ו־{cap} לוקח שם בחינם",
 "sum_punished": "המהלך שהכריע: אחרי הטעות {opp} שיחקת {san} וזכית ב{gain}.",
 "sum_punished_setup": "המהלך שהכריע: {prev} הכין את התרגיל. אחרי הטעות {opp} בא {san}, וזכית ב{gain}.",
 "setup_line": "את זה הכנת מהלך קודם: {prev} יצר את האיום, ו־{san} מימש אותו.",
 "hit_pinned": "{p} {attacks} את {t1} ב־{tsq}, ו{he1} לא {can1} לברוח: {pinner} ב־{psq} {pins2} {obj1} ל{t2}",
 "free": "{p} {takes} את {t1} ב־{tsq} ש{was} בלי הגנה",
 "trade_up": "{p} {takes} את {t1} ב־{tsq} ששווה יותר",
 "mate_in": "יש מט ב־{n} מהלכים",
 "mate_now": "זה מט!",
 "promo": "הרגלי מגיע לשורה האחרונה והופך למלכה",
 "check": "שח שמכריח את היריב להגיב",
 "gain": "בסוף השורה הזו {who} מרוויח בערך {n} נקודות חומר",
 "gain_piece": "בסוף השורה הזו {who} זוכה ב{piece}",
 "gain_names": {1: "רגלי", 3: "כלי קל (פרש או רץ)", 5: "צריח", 9: "מלכה"},
 "sac": "זה עולה חומר, אבל לפי המנוע זה עדיין המהלך הכי טוב: כל השאר גרוע יותר",
 "worse": "המהלך לא היה הכי טוב: העמדה נשארה {st}, אבל היה מהלך חזק יותר",
 "who_you": "אתה", "who_opp": "היריב",
 # moments
 "m_error_title": "מהלך {san}: {cls}",
 "m_missed_title": "מהלך {san}: פספסת הזדמנות",
 "m_brill_title": "מהלך {san}: מהלך מבריק !!",
 "brill": "השארת את {p} במקום שבו היריב יכול לקחת {it}. זה נראה כמו טעות, אבל המנוע מאשר שזה המהלך הכי טוב: לקחת {it} לא משתלם ליריב. ההמשך הטוב: {line}",
 "same_again": "אותה הזדמנות חזרה גם {moves}, והיא לא נוצלה. כשמהלך טוב לא נעלם, כדאי לבדוק אותו שוב בכל תור.",
 "m_opp_title": "מהלך {san}: היריב טעה",
 "king_walk": "{san}: שח שמוציא את המלך של היריב מהבית. הוא כבר לא יכול להצריח, ומלך שתקוע במרכז הוא מטרה להתקפה",
 "cls": {"blunder": "בלנדר", "mistake": "טעות", "inaccuracy": "אי־דיוק"},
 "eval_shift": "אחרי המהלך הזה העמדה עברה מ{a} ל{b}",
 "st_me_big": "יתרון גדול לך", "st_me": "יתרון לך", "st_eq": "שוויון", "st_opp": "יתרון ליריב", "st_opp_big": "יתרון גדול ליריב",
 "st_won": "ניצחון בטוח לך", "st_lost": "הפסד כמעט בטוח",
 "why_bad": "למה זה לא טוב: אחרי {san} היריב יכול לשחק {reply}.",
 "why_bad_plain": "למה זה לא טוב: אחרי {san} התשובה הכי טובה של היריב היא {reply}.",
 "better": "מה היה עדיף: {best}.",
 "why_quiet": "אין כאן מלכודת מיידית: המהלך פשוט נותן ליריב משחק נוח יותר",
 "lesson": "💡 הכלל: {x}",
 "L": {"fork": "לפני כל מהלך לבדוק אם יש ליריב משבצת שממנה כלי אחד תוקף שני כלים שלי (מזלג).",
       "self_block": "לפני שמזיזים כלי, לבדוק שהוא לא נעמד בקו שכלי אחר שלך צריך כדי לשמור על משהו.",
       "check_hit": "כשיש לך שח, לבדוק מה כל תשובה של היריב עולה לו. הוא חייב לטפל בשח, ולפעמים לכל התשובות יש מחיר.",
       "pin": "כלי שעומד על קו אחד עם המלך או המלכה שלו יכול להיות מרותק. לבדוק את זה אצלי ואצל היריב.",
       "free": "לפני כל מהלך לשאול: איזה כלי שלי נשאר בלי הגנה אחרי המהלך?",
       "disc": "כשכלי זז, לבדוק איזה קו נפתח מאחוריו. לפעמים כלי אחר תוקף פתאום.",
       "mate": "שחים קודם: לפני כל מהלך לבדוק כל שח שהיריב יכול לתת.",
       "promo": "לפני שמכתירים רגלי, לבדוק מי שומר על משבצת ההכתרה.",
       "tempo": "מהלך שתוקף כלי של היריב מרוויח זמן: הוא חייב לברוח, ואתה ממשיך בתוכנית.",
       "rook7": "צריח בשורה השביעית של היריב חזק מאוד: הוא תוקף את הרגלים מאחור.",
       "endgame": "בסיום: מלך פעיל וצריח פעיל שווים כמעט רגלי.",
       "endgame_k": "בסיום: המלך הוא כלי לוחם. מקדמים אותו למרכז וליד הרגלים, והוא שווה כמעט רגלי.",
       "ep": "לזכור את ההכאה דרך הילוכו: מותר רק במהלך שמיד אחרי שהרגלי קפץ שתי משבצות.",
       "trade_up": "כשאפשר לקחת כלי יקר בכלי זול, לעצור ולבדוק את זה.",
       "quiet": "כשאין טקטיקה, לחפש מהלך שמשפר את הכלי הכי גרוע שלך."},
 "missed_intro": "היריב טעה במהלך הקודם ({opp}), אבל לא ניצלת את זה.",
 "opp_intro": "כאן היריב שיחק {san}, וזו טעות. המהלך החזק בשבילך היה {best}.",
 "you_found": "ומצאת את התשובה הנכונה: {san}.",
 "you_found_alt": "שיחקת {san}, וגם הוא מנצל את הטעות כמעט באותה מידה.",
 "line": "השורה: {line}",
 # opening / habits
 "op_title": "הפתיחה",
 "op_same_piece": "{p} שלך זז {n} פעמים ב־12 המהלכים הראשונים ({moves}). בפתיחה עדיף להזיז כל כלי פעם אחת ולפתח את כולם.",
 "op_undeveloped": "גם במהלך 12 עוד {n} כלים שלך עמדו במקום ההתחלתי: {list}. כלי שלא יצא לא משתתף במשחק.",
 "op_no_castle": "לא הצרחת עד מהלך 15. המלך במרכז הוא מטרה נוחה.",
 "op_castle_ok": "הצרחת במהלך {n}, יפה.",
 "op_early_queen": "המלכה יצאה מוקדם (מהלך {n}). מלכה שיוצאת מוקדם הופכת למטרה, והיריב מפתח כלים תוך כדי שהוא תוקף אותה.",
 "op_good": "בפתיחה שיחקת טוב: הכלים יצאו והמלך במקום בטוח.",
 "king_title": "בטחון המלך",
 "king_pawns": "הזזת רגלים לפני המלך המוצרח ({moves}). כל מהלך כזה פותח חורים שהיריב יכול לנצל.",
 # summary
 "sum_title": "סיכום המאמן",
 "sum_result_win": "ניצחת", "sum_result_loss": "הפסדת", "sum_result_draw": "תיקו",
 "sum_acc": "הדיוק שלך {a}%, של היריב {b}%.",
 "sum_turn": "נקודת המפנה: מהלך {san}. לפניו המצב היה {before}, ואחריו {after}.",
 "sum_clean": "לא הייתה טעות אחת שהפכה את המשחק. המשחק הוכרע בהדרגה.",
 "sum_opp_missed": "גם ליריב היו טעויות ({n} גדולות), אז היו לך הזדמנויות לחזור.",
 "lessons_title": "מה לקחת מהמשחק",
 "ls_hung": "לפני כל מהלך לבדוק: אחרי המהלך שלי, איזה כלי שלי נשאר בלי הגנה?",
 "ls_fork": "לחפש מזלגות: משבצת שממנה כלי אחד תוקף שני כלים יקרים, בעיקר פרש ומלכה.",
 "ls_pin": "כשהמלכה או המלך של היריב עומדים על אותו קו עם כלי אחר שלו, לבדוק אם אפשר לרתק.",
 "ls_mate": "כשיש שחים, לבדוק אותם קודם. לפעמים יש מט.",
 "ls_missed": "כשהיריב טועה, לעצור ולשאול: מה השתנה? מה הוא השאיר פתוח?",
 "ls_king": "לא להזיז את הרגלים שלפני המלך המוצרח בלי סיבה טובה.",
 "ls_opening": "בפתיחה: כל כלי פעם אחת, הצרחה מוקדמת, ורק אחר כך תוכניות.",
 "ls_default": "להמשיך לעבור על הטעויות בכפתור \"הטעות הבאה שלי\" ולנסות למצוא בעצמך את המהלך הטוב לפני שלוחצים \"הראה\".",
 "no_analysis": "צריך קודם לנתח את המשחק.",
},
"en": {
 "piece": {chess.PAWN: "the pawn", chess.KNIGHT: "the knight", chess.BISHOP: "the bishop", chess.ROOK: "the rook", chess.QUEEN: "the queen", chess.KING: "the king"},
 "piece_a": {chess.PAWN: "a pawn", chess.KNIGHT: "a knight", chess.BISHOP: "a bishop", chess.ROOK: "a rook", chess.QUEEN: "the queen", chess.KING: "the king"},
 "your": "your", "his": "the opponent's",
 "fork": "{p} on {sq} attacks {t1} and {t2} at the same time (a fork)",
 "check_rep": "the check forces the opponent to choose, and every answer costs something: {opts}",
 "check_rep_some": "after the check: {opts}",
 "cr_take": "if {r}, then {c} {takes} {t} on {tsq}",
 "cr_castle": "if {r}, his king moves and loses the right to castle",
 "cr_best": "his best answer is {r}",
 "check_hit": "{p} on {sq} gives check and at the same time attacks {t1} on {tsq}, which has no defender. The opponent must deal with the check first and may not be able to save {t2} too",
 "check_hit_opp": "{p} on {sq} gives check and at the same time attacks {t1} on {tsq}, which has no defender. You must deal with the check first and may not be able to save {t2} too",
 "pin_abs": "{p} on {sq} pins {t1} on {tsq} to the king, so it cannot move",
 "pin_rel": "{p} on {sq} pins {t1} on {tsq}: if it moves, {t2} behind it falls",
 "skewer": "{p} on {sq} attacks {t1} on {tsq}, and when it runs, {t2} behind it falls",
 "discovered": "the move opens a line: {a} on {asq} now attacks {t} on {tsq} (a discovered attack)",
 "tempo": "{p} attacks {t1} on {tsq}, and it has to move, so you gain time",
 "no_recap": "and why not recapture? After {r} comes {om}: a discovered attack, and {t} on {sq} is lost",
 "no_recap2": "and why not recapture? {r} opens a line and {om} follows: {t} on {sq} is lost",
 "no_recap3": "and why not recapture? After {r} comes {om}, and {t} on {sq} is lost",
 "ep": "this is en passant: the opponent's pawn jumped two squares and landed next to yours, so you may take it as if it had moved one square. It is only allowed right away, on the next move",
 "hung_big": "your {t} is left where the opponent's {cap} can take it{takes}. Even when the position is already hard, don't give such a piece away",
 "rook7": "{p} gets to the seventh rank and attacks the pawns from behind, where they have no protection",
 "king_hunt": "your king gets exposed to a chain of checks: the opponent's pieces work together against it, so before such a move check which checks the opponent gets",
 "king_active": "in the endgame the king is a fighting piece: bring it toward the centre and the pawns, don't leave it behind",
 "rook_active": "in rook endgames the rook must be active: attacking the opponent's pawns or cutting off his king, not sitting passively",
 "rook_behind": "in rook endgames the rook belongs behind the passed pawn: it pushes it forward and guards it all the way",
 "promo_lost": "the promotion square {sq} is guarded by {p} on {from_}, so the new piece is taken at once. Before promoting, check who guards the square",
 "trade": "{p} takes {t1} on {tsq} and trades it off{trades}",
 "backrank": "a back-rank mate: the king's own pawns block its escape",
 "sum_win_errs": "Your opponent made {n} big mistakes{moves}, and you knew how to use them.",
 "sum_win_errs_1": "Your opponent made one big mistake{moves}, and you knew how to use it.",
 "sum_finish_mate": "You finished with mate: {san}.",
 "sum_faster_mate": "There were also faster mates: {lst}. When the opponent's king is exposed, check all the checks first, not only the first one you see.",
 "fm_item": "on {san} there was mate in {k} ({line})",
 "self_block": "the move blocks a line of defence: {p} on {sq} {stands} between {d} on {dsq} and {x}, so {x} is left unguarded and {cap} takes there for free",
 "sum_punished": "The decisive moment: after the mistake {opp} you played {san} and won {gain}.",
 "sum_punished_setup": "The decisive moment: {prev} set up the tactic. After the mistake {opp} came {san}, and you won {gain}.",
 "setup_line": "You prepared this one move earlier: {prev} created the threat, and {san} carried it out.",
 "hit_pinned": "{p} attacks {t1} on {tsq}, and it cannot run away: {pinner} on {psq} {pins2} {obj1} to {t2}",
 "free": "{p} takes {t1} on {tsq}, which was not defended",
 "trade_up": "{p} takes {t1} on {tsq}, which is worth more",
 "mate_in": "there is mate in {n}",
 "mate_now": "that is checkmate!",
 "promo": "the pawn reaches the last rank and becomes a queen",
 "check": "a check that forces the opponent to react",
 "gain": "at the end of this line {who} win about {n} points of material",
 "gain_piece": "at the end of this line {who} win {piece}",
 "gain_names": {1: "a pawn", 3: "a minor piece", 5: "a rook", 9: "the queen"},
 "sac": "it costs material, but the engine still rates it best: everything else is worse",
 "worse": "not the best move: the position stayed {st}, but there was a stronger move",
 "who_you": "you", "who_opp": "your opponent would",
 "m_error_title": "Move {san}: {cls}",
 "m_missed_title": "Move {san}: a missed chance",
 "m_brill_title": "Move {san}: brilliant !!",
 "brill": "You left {p} where the opponent can take it. It looks like a mistake, but the engine confirms it is the best move: taking it does not pay off for him. The best continuation: {line}",
 "same_again": "The same chance came back {moves}, and it was missed again. When a good move is still there, check it again every turn.",
 "m_opp_title": "Move {san}: your opponent erred",
 "king_walk": "{san}: a check that drives the enemy king out - it can no longer castle, and a king stuck in the centre is a target",
 "cls": {"blunder": "blunder", "mistake": "mistake", "inaccuracy": "inaccuracy"},
 "eval_shift": "after this move the position went from {a} to {b}",
 "st_me_big": "a big advantage for you", "st_me": "an advantage for you", "st_eq": "equal", "st_opp": "an advantage for your opponent", "st_opp_big": "a big advantage for your opponent",
 "st_won": "winning for you", "st_lost": "almost lost",
 "why_bad": "Why it is bad: after {san} your opponent can play {reply}.",
 "why_bad_plain": "Why it is bad: after {san} your opponent's best answer is {reply}.",
 "better": "What was better: {best}.",
 "why_quiet": "there is no immediate trap: the move simply gives your opponent an easier game",
 "lesson": "💡 Rule: {x}",
 "L": {"fork": "Before each move, check whether the opponent has a square from which one piece attacks two of yours (a fork).",
       "self_block": "Before moving a piece, check that it does not stand in a line another of your pieces needs to guard something.",
       "check_hit": "When you have a check, look at what each of the opponent's answers costs him. He must answer the check, and sometimes every answer has a price.",
       "pin": "A piece standing on one line with its king or queen can be pinned. Check it for you and for your opponent.",
       "free": "Before each move ask: which of my pieces is left undefended after it?",
       "disc": "When a piece moves, check which line opens behind it. Another piece may suddenly attack.",
       "mate": "Checks first: before each move, look at every check your opponent can give.",
       "promo": "Before promoting a pawn, check who guards the promotion square.",
       "tempo": "A move that attacks an enemy piece gains time: it must run, and you go on with your plan.",
       "rook7": "A rook on the opponent's seventh rank is very strong: it attacks the pawns from behind.",
       "endgame": "In the endgame an active king and an active rook are worth almost a pawn.",
       "endgame_k": "In the endgame the king is a fighting piece: bring it to the centre and next to the pawns – an active king is worth almost a pawn.",
       "ep": "Remember en passant: it is allowed only on the move right after the pawn jumped two squares.",
       "trade_up": "When you can take an expensive piece with a cheap one, stop and check it.",
       "quiet": "When there is no tactic, look for a move that improves your worst piece."},
 "missed_intro": "Your opponent made a mistake on the previous move ({opp}), but you did not punish it.",
 "opp_intro": "Here your opponent played {san}, which is a mistake. The strong move for you was {best}.",
 "you_found": "And you found the right answer: {san}.",
 "you_found_alt": "You played {san}, which uses the mistake almost as well.",
 "line": "The line: {line}",
 "op_title": "The opening",
 "op_same_piece": "Your {p} moved {n} times in the first 12 moves ({moves}). In the opening it is better to move each piece once and develop them all.",
 "op_undeveloped": "Even at move 12, {n} of your pieces were still on their starting squares: {list}. A piece that never comes out does not take part in the game.",
 "op_no_castle": "You had not castled by move 15. A king in the center is an easy target.",
 "op_castle_ok": "You castled on move {n}, well done.",
 "op_early_queen": "Your queen came out early (move {n}). An early queen becomes a target, and the opponent develops pieces while attacking it.",
 "op_good": "Your opening was good: your pieces came out and your king was safe.",
 "king_title": "King safety",
 "king_pawns": "You moved pawns in front of your castled king ({moves}). Each such move creates holes your opponent can use.",
 "sum_title": "Coach summary",
 "sum_result_win": "You won", "sum_result_loss": "You lost", "sum_result_draw": "Draw",
 "sum_acc": "Your accuracy {a}%, your opponent's {b}%.",
 "sum_turn": "Turning point: move {san}. Before it the position was {before}, after it {after}.",
 "sum_clean": "There was no single big mistake. The game was decided gradually.",
 "sum_opp_missed": "Your opponent also made mistakes ({n} big ones), so you had chances to come back.",
 "lessons_title": "What to take from this game",
 "ls_hung": "Before every move, check: after my move, which of my pieces is left undefended?",
 "ls_fork": "Look for forks: a square from which one piece attacks two valuable pieces, especially with knights and the queen.",
 "ls_pin": "When the opponent's queen or king stands on a line with another of his pieces, check whether you can pin it.",
 "ls_mate": "When you have checks, look at them first. Sometimes there is mate.",
 "ls_missed": "When your opponent makes a mistake, stop and ask: what changed? What did he leave open?",
 "ls_king": "Do not move the pawns in front of your castled king without a good reason.",
 "ls_opening": "In the opening: each piece once, castle early, and only then make plans.",
 "ls_default": "Keep going through your mistakes with \"My next mistake\" and try to find the good move yourself before pressing \"Show\".",
 "no_analysis": "Analyse the game first.",
}}

def _status(cp, me_white, T):
    a = cp if me_white else -cp
    if a >= 9000: return T["st_won"]
    if a <= -9000: return T["st_lost"]
    if a >= 300: return T["st_me_big"]
    if a >= 80: return T["st_me"]
    if a > -80: return T["st_eq"]
    if a > -300: return T["st_opp"]
    return T["st_opp_big"]

def _material(b, color):
    return sum(VAL[p.piece_type] for p in b.piece_map().values() if p.color == color and p.piece_type != chess.KING)

FEM = {chess.QUEEN}
def _g(lang, ptype, key):
    """Hebrew verb/pronoun forms by grammatical gender of the piece."""
    if lang != "he":
        return {"attacks": "attacks", "pins": "pins", "takes": "takes", "he1": "it", "can1": "can", "moves1": "moves",
                "runs1": "runs", "suf1": "", "falls2": "falls", "was": "was", "must1": "must"}[key]
    f = ptype in FEM
    return {"attacks": "תוקפת" if f else "תוקף", "pins": "מרתקת" if f else "מרתק", "takes": "לוקחת" if f else "לוקח",
            "he1": "היא" if f else "הוא", "can1": "יכולה" if f else "יכול", "moves1": "תזוז" if f else "יזוז",
            "runs1": "תברח" if f else "יברח", "suf1": "ה" if f else "ו", "falls2": "נופלת" if f else "נופל",
            "was": "הייתה" if f else "היה", "must1": "חייבת" if f else "חייב"}[key]

def _owner(T, piece_color, me):
    return T["your"] if piece_color == me else T["his"]

def _pname(T, ptype, color, me, lang):
    n = T["piece"][ptype]
    if lang == "he":
        return f'{n} {_owner(T, color, me)}'
    return n.replace("the ", ("your " if color == me else "the opponent's "), 1)

def motifs(board, move, me, lang, recapture=False):
    """Describe the tactical idea of `move` played in `board` (side to move = mover)."""
    T = TXT[lang]
    out = []
    mover = board.turn
    piece = board.piece_at(move.from_square)
    if not piece:
        return out
    cap = board.piece_at(move.to_square)
    b2 = board.copy(stack=False); b2.push(move)
    sq = chess.square_name(move.to_square)
    P = _pname(T, piece.piece_type, mover, me, lang)
    if b2.is_checkmate():
        k = b2.king(b2.turn)
        return [T["mate_now"] + (" " + T["backrank"] if _is_backrank(b2) else "")]
    if move.promotion:
        out.append(T["promo"])
    if board.is_en_passant(move):
        out.append(T["ep"])
    # captures
    if cap and not recapture:
        defended = board.is_attacked_by(cap.color, move.to_square)
        if not defended:
            out.append(T["free"].format(p=P, t1=_pname(T, cap.piece_type, cap.color, me, lang), tsq=sq,
                                        takes=_g(lang, piece.piece_type, "takes"), was=_g(lang, cap.piece_type, "was")))
        elif VAL[cap.piece_type] > VAL[piece.piece_type]:
            out.append(T["trade_up"].format(p=P, t1=_pname(T, cap.piece_type, cap.color, me, lang), tsq=sq,
                                            takes=_g(lang, piece.piece_type, "takes")))
    # fork
    targets = []
    for t in b2.attacks(move.to_square):
        p = b2.piece_at(t)
        if p and p.color != mover and p.piece_type != chess.PAWN:
            if p.piece_type == chess.KING or VAL[p.piece_type] > VAL[piece.piece_type] or not b2.is_attacked_by(not mover, t):
                targets.append((VAL[p.piece_type], t, p))
    if len(targets) >= 2:
        # not a real fork when the opponent can just take the forking piece (for free, or with a cheaper piece)
        defended = b2.is_attacked_by(mover, move.to_square)
        for r in b2.legal_moves:
            if r.to_square == move.to_square:
                cp = b2.piece_at(r.from_square)
                if not defended or VAL[cp.piece_type] <= VAL[piece.piece_type]:
                    targets = []
                    break
    if len(targets) >= 2:
        targets.sort(reverse=True)
        (_, s1, p1), (_, s2, p2) = targets[:2]
        out.append(T["fork"].format(p=P, sq=sq, attacks=_g(lang, piece.piece_type, "attacks"), t1=_pname(T, p1.piece_type, p1.color, me, lang) + f" ({chess.square_name(s1)})",
                                    t2=_pname(T, p2.piece_type, p2.color, me, lang) + f" ({chess.square_name(s2)})"))
    # pins and skewers by a sliding piece
    if piece.piece_type in (chess.BISHOP, chess.ROOK, chess.QUEEN) or (move.promotion and move.promotion == chess.QUEEN):
        ptype = move.promotion or piece.piece_type
        dirs = []
        if ptype in (chess.BISHOP, chess.QUEEN): dirs += [(1, 1), (1, -1), (-1, 1), (-1, -1)]
        if ptype in (chess.ROOK, chess.QUEEN): dirs += [(1, 0), (-1, 0), (0, 1), (0, -1)]
        f0, r0 = chess.square_file(move.to_square), chess.square_rank(move.to_square)
        for df, dr in dirs:
            seen = []
            f, r = f0 + df, r0 + dr
            while 0 <= f < 8 and 0 <= r < 8 and len(seen) < 2:
                s = chess.square(f, r)
                p = b2.piece_at(s)
                if p:
                    if p.color == mover:
                        break
                    seen.append((s, p))
                f += df; r += dr
            if len(seen) == 2:
                (s1, p1), (s2, p2) = seen
                if p1.piece_type == chess.PAWN:
                    continue
                G = dict(pins=_g(lang, ptype, "pins"), attacks=_g(lang, ptype, "attacks"), he1=_g(lang, p1.piece_type, "he1"),
                         can1=_g(lang, p1.piece_type, "can1"), moves1=_g(lang, p1.piece_type, "moves1"), runs1=_g(lang, p1.piece_type, "runs1"),
                         suf1=_g(lang, p1.piece_type, "suf1"), falls2=_g(lang, p2.piece_type, "falls2"))
                if p2.piece_type == chess.KING:
                    out.append(T["pin_abs"].format(p=P, sq=sq, t1=_pname(T, p1.piece_type, p1.color, me, lang), tsq=chess.square_name(s1), **G))
                elif VAL[p2.piece_type] > VAL[p1.piece_type] and VAL[p2.piece_type] >= 3:
                    out.append(T["pin_rel"].format(p=P, sq=sq, t1=_pname(T, p1.piece_type, p1.color, me, lang), tsq=chess.square_name(s1),
                                                   t2=_pname(T, p2.piece_type, p2.color, me, lang), **G))
                elif (p1.piece_type == chess.KING or VAL[p1.piece_type] > VAL[p2.piece_type]) and VAL[p2.piece_type] >= 3:
                    out.append(T["skewer"].format(p=P, sq=sq, t1=_pname(T, p1.piece_type, p1.color, me, lang), tsq=chess.square_name(s1),
                                                  t2=_pname(T, p2.piece_type, p2.color, me, lang), **G))
    # discovered attack (another piece of the mover now attacks something valuable)
    before = {s: set(board.attacks(s)) for s, p in board.piece_map().items()
              if p.color == mover and p.piece_type in (chess.BISHOP, chess.ROOK, chess.QUEEN) and s != move.from_square}
    for s, att in before.items():
        if b2.piece_at(s) is None:
            continue
        for t in set(b2.attacks(s)) - att:
            p = b2.piece_at(t)
            if move.from_square not in chess.SquareSet(chess.between(s, t)):
                continue
            if p and p.color != mover and (p.piece_type == chess.KING or VAL[p.piece_type] >= 5 or
                                           (VAL[p.piece_type] >= 3 and not b2.is_attacked_by(p.color, t))):
                ap = b2.piece_at(s)
                out.append(T["discovered"].format(a=_pname(T, ap.piece_type, ap.color, me, lang), asq=chess.square_name(s),
                                                  attacks=_g(lang, ap.piece_type, "attacks"),
                                                  t=_pname(T, p.piece_type, p.color, me, lang), tsq=chess.square_name(t)))
                break
        else:
            continue
        break
    # gaining time: attacking the queen (or a rook with a smaller piece)
    if not cap and not any(T["fork"].split("{")[0] in x for x in out):
        for t in b2.attacks(move.to_square):
            tp = b2.piece_at(t)
            if tp and tp.color != mover and (tp.piece_type == chess.QUEEN or (tp.piece_type == chess.ROOK and VAL[piece.piece_type] < 5)) \
                    and not b2.is_attacked_by(not mover, move.to_square) or (tp and tp.color != mover and tp.piece_type == chess.QUEEN and VAL[piece.piece_type] < 9):
                out.append(T["tempo"].format(p=P, attacks=_g(lang, piece.piece_type, "attacks"), t1=_pname(T, tp.piece_type, tp.color, me, lang),
                                             tsq=chess.square_name(t), he1=_g(lang, tp.piece_type, "he1"), must1=_g(lang, tp.piece_type, "must1")))
                break
    # attacking a piece that is pinned (it cannot simply run away)
    for t in b2.attacks(move.to_square):
        tp = b2.piece_at(t)
        if not tp or tp.color == mover or tp.piece_type in (chess.KING, chess.PAWN):
            continue
        tf, tr = chess.square_file(t), chess.square_rank(t)
        found = None
        for df, dr in [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)]:
            # walk one way to find an attacker of the mover, the other way to find what stands behind
            def walk(dx, dy):
                f, r = tf + dx, tr + dy
                while 0 <= f < 8 and 0 <= r < 8:
                    q = chess.square(f, r)
                    if b2.piece_at(q):
                        return q, b2.piece_at(q)
                    f += dx; r += dy
                return None, None
            sq_a, pa = walk(df, dr)
            sq_b, pb = walk(-df, -dr)
            if not pa or not pb or pa.color != mover or pb.color == mover:
                continue
            diag = df != 0 and dr != 0
            if (diag and pa.piece_type in (chess.BISHOP, chess.QUEEN)) or (not diag and pa.piece_type in (chess.ROOK, chess.QUEEN)):
                if pb.piece_type == chess.KING or VAL[pb.piece_type] >= VAL[tp.piece_type]:
                    found = (sq_a, pa, sq_b, pb)
                    break
        if found and t != move.to_square and found[0] != move.to_square:
            sq_a, pa, sq_b, pb = found
            out.append(T["hit_pinned"].format(p=P, attacks=_g(lang, piece.piece_type, "attacks"), t1=_pname(T, tp.piece_type, tp.color, me, lang),
                                              tsq=chess.square_name(t),
                                              pinner=_pname(T, pa.piece_type, pa.color, me, lang), psq=chess.square_name(sq_a),
                                              pins2=_g(lang, pa.piece_type, "pins"),
                                              obj1=(("אותה" if tp.piece_type in FEM else "אותו") if lang == "he" else "it"),
                                              t2=(lambda n: n[1:] if lang == "he" and n.startswith("ה") else n)(_pname(T, pb.piece_type, pb.color, me, lang)),
                                              he1=_g(lang, tp.piece_type, "he1"), can1=_g(lang, tp.piece_type, "can1")))
            break
    if not out and cap and not recapture and VAL[cap.piece_type] == VAL[piece.piece_type] and cap.piece_type != chess.PAWN:
        out.append(T["trade"].format(p=P, takes=_g(lang, piece.piece_type, "takes"), t1=_pname(T, cap.piece_type, cap.color, me, lang), tsq=sq,
                                     trades=("" if lang == "en" else ("ומחליפה " if piece.piece_type in FEM else "ומחליף ") + ("אותה" if cap.piece_type in FEM else "אותו"))))
    if not out and piece.piece_type == chess.ROOK:
        rel = lambda q: chess.square_rank(q) if mover == chess.WHITE else 7 - chess.square_rank(q)
        if rel(move.to_square) == 6 and rel(move.from_square) != 6 and \
                any(rel(q) == 6 for q in b2.pieces(chess.PAWN, not mover)):
            out.append(T["rook7"].format(p=P))
    if b2.is_check() and not any(T["fork"].split("{")[0] in x for x in out) and not b2.is_checkmate():
        # a check that also hits an undefended piece or pawn
        # (not when the opponent can simply take the checking piece - e.g. the "attacked" rook just takes the queen)
        safe = True
        defended = b2.is_attacked_by(mover, move.to_square)
        for r in b2.legal_moves:
            if r.to_square == move.to_square:
                cp = b2.piece_at(r.from_square)
                if not defended or VAL[cp.piece_type] <= VAL[piece.piece_type]:
                    safe = False
                    break
        hits = []
        for t in b2.attacks(move.to_square):
            p = b2.piece_at(t)
            if p and p.color != mover and p.piece_type != chess.KING and not b2.is_attacked_by(not mover, t):
                hits.append((VAL[p.piece_type], t, p))
        if hits and safe:
            hits.sort(reverse=True)
            _, ts, tp = hits[0]
            out.append(T["check_hit" if mover == me else "check_hit_opp"].format(p=P, sq=sq, gives=("נותנת" if piece.piece_type in FEM else "נותן") if lang == "he" else "",
                                             attacks=("תוקפת" if piece.piece_type in FEM else "תוקף") if lang == "he" else "attacks",
                                             t1=_pname(T, tp.piece_type, tp.color, me, lang), tsq=chess.square_name(ts),
                                             lo=("לה" if tp.piece_type in FEM else "לו") if lang == "he" else "",
                                             t2=T["piece"][tp.piece_type] if lang == "he" else T["piece"][tp.piece_type].replace("the ", "the ")))
    if not out and b2.is_check():
        out.append(T["check"])
    return out

def _line_outcome(board, san_line, me, lang, plies=6):
    """Play the line (continuing while captures happen, up to 10 plies) and return the material change for `me`."""
    b = board.copy(stack=False)
    start = _material(b, me) - _material(b, not me)
    played, last_capture = 0, False
    for s in san_line[:10]:
        try:
            m = b.parse_san(s)
        except ValueError:
            break
        is_cap = b.is_capture(m)
        if played >= plies and not is_cap and not last_capture:
            break
        b.push(m)
        played += 1
        last_capture = is_cap
        if b.is_checkmate():
            return ("mate", (played + 1) // 2)
    return ("mat", (_material(b, me) - _material(b, not me)) - start)

def _gain_text(T, gain, mover_is_me):
    n = abs(gain)
    if n < 2:
        return ""
    who = T["who_you"] if (gain > 0) == mover_is_me or (gain > 0 and mover_is_me) else T["who_opp"]
    who = T["who_you"] if gain > 0 else T["who_opp"]
    names = {3: "piece_a_minor", 5: chess.ROOK, 9: chess.QUEEN}
    return T["gain"].format(who=who, n=n)

def _numbered(start_board, sans, n=6):
    b = start_board.copy(stack=False)
    out = []
    for i, s in enumerate(sans[:n]):
        if b.turn == chess.WHITE:
            out.append(f"{b.fullmove_number}.{s}")
        elif i == 0:
            out.append(f"{b.fullmove_number}...{s}")
        else:
            out.append(s)
        try:
            b.push_san(s)
        except ValueError:
            break
    return L(" ".join(out))

def _explain_line(board, sans, me, lang, role="mine", context=0):
    """Tactical ideas along the line for the side that starts it + what the line wins.
    role="mine": a line I should have played; role="reply": the opponent's refutation."""
    T = TXT[lang]
    if not sans:
        return []
    parts = []
    b = board.copy(stack=False)
    mover = b.turn if not context else (not b.turn)
    prev = None
    checks = 0
    for i, s in enumerate(sans[:6 + context]):
        try:
            m = b.parse_san(s)
        except ValueError:
            break
        recap = prev is not None and b.is_capture(m) and prev[1] and prev[0] == m.to_square
        if prev is not None and len(prev) > 2 and prev[2] and m.to_square == prev[0] and b.is_capture(m) and len(parts) < 3:
            pc = b.piece_at(m.from_square)
            txt = T["promo_lost"].format(sq=chess.square_name(m.to_square), p=_pname(T, pc.piece_type, pc.color, me, lang),
                                         from_=chess.square_name(m.from_square))
            label = (f"{b.fullmove_number}." if b.turn == chess.WHITE else f"{b.fullmove_number}...") + s
            parts.append(f"{L(label)}: {txt}")
            prev = (m.to_square, True, False)
            b.push(m)
            continue
        if i >= context and b.turn == mover and len(parts) < 2:
            label = (f"{b.fullmove_number}." if b.turn == chess.WHITE else f"{b.fullmove_number}...") + s
            for x in motifs(b, m, me, lang, recap):
                if x != T["check"] and not any(x in q for q in parts):
                    parts.append(f"{L(label)}: {x}")
                    break
        prev = (m.to_square, b.is_capture(m), bool(m.promotion))
        was_cap = b.is_capture(m)
        if b.turn == mover and b.gives_check(m):
            checks += 1
        b.push(m)
        if was_cap and i >= context and b.turn != mover and i + 1 < len(sans) and len(parts) < 2:
            try:
                nx = b.parse_san(sans[i + 1])
            except ValueError:
                nx = None
            if nx is not None and nx.to_square != m.to_square:
                x = _no_recapture(b, m.to_square, me, lang)
                if x:
                    parts.append(x)
    if role == "reply" and checks >= 3:
        parts = [T["king_hunt"]] + parts[:1]
    kind, val = _line_outcome(board, sans, me, lang)
    if kind == "mate":
        if not any(T["mate_now"] in p for p in parts):
            parts.append(T["mate_in"].format(n=val))
        return parts[:3]
    names = T["gain_names"]
    good_for_me = val > 0
    if role == "mine" and val < 0:
        parts.append(T["sac"])
    elif role == "reply" and val > 0:
        pass
    elif abs(val) >= 1:
        who = T["who_you"] if good_for_me else T["who_opp"]
        if abs(val) in names:
            parts.append(T["gain_piece"].format(who=who, piece=names[abs(val)]))
        else:
            parts.append(T["gain"].format(who=who, n=abs(val)))
    return parts[:3]

def _no_recapture(b, sq, me, lang):
    """b: the side to move just lost a piece on sq. If taking back walks into a
    discovered attack, or opens a line that loses a big piece, explain it."""
    T = TXT[lang]
    victim = b.turn
    for r in b.legal_moves:
        if r.to_square != sq:
            continue
        b2 = b.copy(stack=False)
        rs = b2.san(r)
        b2.push(r)
        mine = b2.piece_at(sq)
        if mine is None:
            continue
        # the simplest reason first: the piece that took back is simply taken (19...Qxg5)
        oms = sorted(b2.legal_moves, key=lambda x: 0 if x.to_square == sq and b2.is_capture(x) else 1)
        for om in oms:
            b3 = b2.copy(stack=False); b3.push(om)
            hit = None
            if om.to_square == sq and b2.is_capture(om) and VAL[mine.piece_type] >= 3 and \
                    (not b2.is_attacked_by(victim, sq) or VAL[b2.piece_type_at(om.from_square)] < VAL[mine.piece_type]):
                hit, key = (sq, mine), "no_recap3"
            elif VAL[mine.piece_type] >= 3 and any(_key_of(x, lang) == "discovered" for x in motifs(b2, om, me, lang)) and \
                    any(a != om.to_square for a in (set(b3.attackers(not victim, sq)) - set(b2.attackers(not victim, sq)))):
                hit, key = (sq, mine), "no_recap"
            elif b2.is_capture(om) and not b.is_attacked_by(not victim, om.to_square):
                tp = b2.piece_at(om.to_square)
                if tp and tp.color == victim and (VAL[tp.piece_type] >= 5 or
                                                  (VAL[tp.piece_type] >= 3 and not b2.is_attacked_by(victim, om.to_square))):
                    hit, key = (om.to_square, tp), "no_recap2"
            if not hit:
                continue
            hsq, hp = hit
            label = f"{b.fullmove_number}." if b.turn == chess.WHITE else f"{b.fullmove_number}..."
            ol = f"{b2.fullmove_number}." if b2.turn == chess.WHITE else f"{b2.fullmove_number}..."
            fe = "ת" if (lang == "he" and hp.piece_type in FEM) else ""
            return T[key].format(r=L(label + rs), om=L(ol + b2.san(om)), t=_pname(T, hp.piece_type, hp.color, me, lang),
                                 sq=chess.square_name(hsq), fe=fe)
    return None

_KEYRE = {}
def _key_of(text, lang):
    """Which TXT template produced this explanation (fork, pin_abs, ...)."""
    if lang not in _KEYRE:
        lst = []
        for k, v in TXT[lang].items():
            if isinstance(v, str) and "{" in v or k in ("discovered", "mate_now", "sac", "king_hunt", "king_active", "rook_active", "rook_behind", "check", "promo", "ep"):
                if not isinstance(v, str):
                    continue
                pat = re.escape(v)
                pat = re.sub(r"\\\{[a-z0-9_]+\\\}", ".*?", pat)
                lst.append((len(re.sub(r"\{[a-z0-9_]+\}", "", v)), k, re.compile(pat + "$", re.S)))
        lst.sort(reverse=True)
        _KEYRE[lang] = lst
    t = text.split("\u2069: ", 1)[1] if text.startswith("\u2066") and "\u2069: " in text else text
    for _, k, rx in _KEYRE[lang]:
        if rx.match(t):
            return k
    return None

_LESSON = {"fork": "fork", "pin_abs": "pin", "pin_rel": "pin", "skewer": "pin", "hit_pinned": "pin", "free": "free",
           "hung_big": "free", "discovered": "disc", "no_recap": "disc", "no_recap2": "disc", "no_recap3": "free", "mate_now": "mate", "mate_in": "mate",
           "king_hunt": "mate", "promo_lost": "promo", "tempo": "tempo", "rook7": "rook7", "king_active": "endgame",
           "rook_active": "endgame", "rook_behind": "endgame", "ep": "ep", "trade_up": "trade_up", "check_hit": "check_hit", "check_rep": "check_hit", "check_rep_some": "check_hit", "check_hit_opp": "mate", "self_block": "self_block"}

def _check_replies(board, sans, me, lang):
    """The best move is a quiet check: what does each answer cost the opponent?"""
    T = TXT[lang]
    try:
        mv = board.parse_san(sans[0])
    except ValueError:
        return None
    mover = board.turn
    b2 = board.copy(stack=False); b2.push(mv)
    if not b2.is_check() or b2.is_checkmate():
        return None
    def nm(b, m):
        n = b.fullmove_number
        return L((f"{n}." if b.turn == chess.WHITE else f"{n}...") + b.san(m))
    def free_targets(b):
        res = {}
        for m in b.legal_moves:
            if b.is_capture(m) and not b.is_en_passant(m):
                v = b.piece_at(m.to_square)
                if v and v.piece_type != chess.KING and not b.is_attacked_by(not b.turn, m.to_square):
                    if m.to_square not in res or VAL[b.piece_type_at(m.from_square)] < VAL[b.piece_type_at(res[m.to_square].from_square)]:
                        res[m.to_square] = m
        return res
    best_r = None
    if len(sans) > 1:
        try:
            best_r = b2.parse_san(sans[1])
        except ValueError:
            best_r = None
    opts, free_cnt = [], 0
    replies = list(b2.legal_moves)
    if len(replies) > 6:
        return None
    for r in replies:
        if r == best_r:
            continue
        b3 = b2.copy(stack=False); b3.push(r)
        txt = None
        tg = free_targets(b3)
        if tg:
            sq_, cm = max(tg.items(), key=lambda kv: VAL[b3.piece_type_at(kv[0])])
            if VAL[b3.piece_type_at(sq_)] >= 1:
                pt = b3.piece_type_at(cm.from_square)
                txt = T["cr_take"].format(r=nm(b2, r), c=nm(b3, cm), takes=_g(lang, pt, "takes") if lang == "he" else "takes",
                                          t=_pname(T, b3.piece_type_at(sq_), not mover, me, lang), tsq=chess.square_name(sq_))
        if not txt and b2.piece_type_at(r.from_square) == chess.KING and not b2.is_castling(r) and b2.has_castling_rights(not mover):
            txt = T["cr_castle"].format(r=nm(b2, r))
        if txt:
            opts.append(txt); free_cnt += 1
    if not opts:
        return None
    every = free_cnt == len(replies) - (1 if best_r in replies else 0)
    if best_r is not None and best_r in replies:
        opts.append(T["cr_best"].format(r=nm(b2, best_r)))
    return T["check_rep" if every else "check_rep_some"].format(opts="; ".join(opts[:4]))

def _king_walk(b, pv, lang):
    """No material in the line, but its first move is a check that makes the uncastled king walk (12.Bh5+ Kd7)."""
    try:
        b2 = b.copy(stack=False)
        m1 = b2.parse_san(pv[0])
        if len(pv) < 2 or not b2.has_castling_rights(not b2.turn):
            return None
        b2.push(m1)
        if not b2.is_check():
            return None
        m2 = b2.parse_san(pv[1])
        if b2.piece_type_at(m2.from_square) != chess.KING or b2.is_castling(m2):
            return None
        lab = f"{b.fullmove_number}." if b.turn == chess.WHITE else f"{b.fullmove_number}..."
        return TXT[lang]["king_walk"].format(san=L(lab + pv[0]))
    except Exception:
        return None

def _setup_move(an, i, mc):
    """an[i] is the opponent's mistake, an[i+1] my answer. Was an[i-1] my good move with the same piece - the move that set it up?"""
    if i < 1 or i + 1 >= len(an):
        return None
    prev, nx = an[i - 1], an[i + 1]
    if prev["color"] != mc or prev.get("cls") not in ("best", "excellent", "great", "brilliant"):
        return None
    try:
        if prev["uci"][2:4] != nx["uci"][0:2]:
            return None
    except (KeyError, TypeError):
        return None
    return prev

def _is_backrank(b):
    """b is checkmate: is it a real back-rank mate (own pawns in front of the king, checked along the edge rank)?"""
    k = b.king(b.turn)
    if k is None or chess.square_rank(k) not in (0, 7):
        return False
    fwd = 1 if chess.square_rank(k) == 0 else -1
    front = [chess.square(f, chess.square_rank(k) + fwd) for f in range(max(0, chess.square_file(k) - 1), min(7, chess.square_file(k) + 1) + 1)]
    own = [q for q in front if b.piece_at(q) and b.piece_at(q).color == b.turn and b.piece_at(q).piece_type == chess.PAWN]
    on_rank = any(chess.square_rank(c) == chess.square_rank(k) and b.piece_type_at(c) in (chess.ROOK, chess.QUEEN) for c in b.checkers())
    return on_rank and len(own) >= 2

def _self_block(board, san, pv, me, lang):
    """Did my move put a piece in the way of my own defender, so the opponent then takes for free?"""
    T = TXT[lang]
    try:
        mv = board.parse_san(san)
    except ValueError:
        return None
    b = board.copy(stack=False); b.push(mv)
    bsq = mv.to_square
    blocker = b.piece_at(bsq)
    for k, s in enumerate(pv[:6]):
        try:
            m = b.parse_san(s)
        except ValueError:
            return None
        if b.piece_at(bsq) != blocker:
            return None
        if b.turn != me and b.is_capture(m) and m.to_square != bsq:
            x = m.to_square
            if not b.is_attacked_by(me, x):
                t = b.copy(stack=False); t.remove_piece_at(bsq)
                for a in t.attackers(me, x):
                    if t.piece_type_at(a) in (chess.BISHOP, chess.ROOK, chess.QUEEN) and bsq in chess.SquareSet(chess.between(a, x)):
                        d = t.piece_at(a)
                        n = b.fullmove_number
                        cap = L((f"{n}." if b.turn == chess.WHITE else f"{n}...") + s)
                        he = lang == "he"
                        return T["self_block"].format(p=_pname(T, blocker.piece_type, me, me, lang), sq=chess.square_name(bsq),
                                                      stands=("עומדת" if blocker.piece_type in FEM else "עומד") if he else "stands",
                                                      d=_pname(T, d.piece_type, me, me, lang), dsq=chess.square_name(a),
                                                      x=chess.square_name(x), cap=cap)
        b.push(m)
    return None

def _is_endgame(b):
    if b.queens:
        return False
    return chess.popcount(b.occupied & ~b.pawns & ~b.kings) <= 4

def _endgame_hint(board, best_san, played_san, me):
    """Plain endgame principle behind the best move, when no tactic explains it."""
    if not _is_endgame(board):
        return None
    try:
        best = board.parse_san(best_san)
        played = board.parse_san(played_san)
    except ValueError:
        return None
    pc = board.piece_at(best.from_square)
    if pc is None:
        return None
    if pc.piece_type == chess.KING:
        def central(sq):
            return -max(abs(chess.square_file(sq) - 3.5), abs(chess.square_rank(sq) - 3.5))
        adv = chess.square_rank(best.to_square) - chess.square_rank(best.from_square)
        if me == chess.BLACK:
            adv = -adv
        if adv > 0 or central(best.to_square) > central(best.from_square) or played.from_square == best.from_square:
            return "king_active"
    if pc.piece_type == chess.ROOK:
        f = chess.square_file(best.to_square)
        for sq in board.pieces(chess.PAWN, me):
            if chess.square_file(sq) != f:
                continue
            ahead = (chess.square_rank(sq) > chess.square_rank(best.to_square)) if me == chess.WHITE else (chess.square_rank(sq) < chess.square_rank(best.to_square))
            opp_block = any(chess.square_file(o) in (f - 1, f, f + 1) and
                            ((chess.square_rank(o) > chess.square_rank(sq)) if me == chess.WHITE else (chess.square_rank(o) < chess.square_rank(sq)))
                            for o in board.pieces(chess.PAWN, not me))
            if ahead and not opp_block:
                return "rook_behind"
        only_rooks = not (board.knights | board.bishops | board.queens)
        if only_rooks and (played.from_square == best.from_square or board.piece_type_at(played.from_square) == chess.ROOK):
            return "rook_active"
    return None

def _cover(board, pv, parts, n=3):
    """Shortest shown line (from n plies) that still contains every move the explanation talks about."""
    start = (board.fullmove_number - 1) * 2 + (0 if board.turn == chess.WHITE else 1)
    need = n
    for num, dots in re.findall("\u2066(\\d+)(\\.+)[^\u2069]*\u2069: ", " ".join(parts)):
        ply = (int(num) - 1) * 2 + (1 if len(dots) > 1 else 0)
        need = max(need, ply - start + 1)
    return _numbered(board, pv, min(need, 8))

def _fmt(cp):
    if cp is None:
        return ""
    if abs(cp) >= 9000:
        return L(("+" if cp > 0 else "-") + "M" + str(10000 - abs(cp)))
    return L(("+" if cp > 0 else "") + f"{cp / 100:.1f}")

def _cap(x):
    return x[:1].upper() + x[1:] if x else x

def _join(parts, lang):
    if lang == "en":
        parts = [_cap(p) for p in parts]
    return "; ".join(parts)

def report(game_row, lang="he"):
    """Build the coach report for one analysed game (dict from the database row)."""
    T = TXT["en" if lang == "en" else "he"]
    lang = "en" if lang == "en" else "he"
    an = game_row.get("analysis")
    if not an:
        return {"error": T["no_analysis"]}
    # a "miss" (letting the opponent's mistake go) is explained like a mistake, under the "missed chance" title
    an = [dict(m, cls="mistake") if m.get("cls") == "miss" else m for m in an]
    me_white = game_row.get("my_color") != "black"
    me = chess.WHITE if me_white else chess.BLACK
    mc = "w" if me_white else "b"
    start_fen = (game_row.get("summary") or {}).get("start_fen") or chess.STARTING_FEN
    boards = [chess.Board(start_fen)]
    for m in an:
        boards.append(chess.Board(m["fen"]))

    def num(m):
        n = (m["ply"] + 1) // 2
        return f"{n}." if m["color"] == "w" else f"{n}..."

    # ---------------- key moments
    moments = []
    for i, m in enumerate(an):
        before = boards[i]
        sgn = 1 if me_white else -1
        allowed_mate = m["color"] == mc and sgn * m["eval"] <= -9000 and sgn * m["eval_before"] > -9000
        if m["color"] == mc and m.get("pv") and m["pv"][0] == m["san"] and m["cls"] != "brilliant":
            continue  # the engine's own choice: nothing to explain
        hung = None
        if m["color"] == mc and m["cls"] not in ("blunder", "mistake", "brilliant", "great") and i + 1 < len(an):
            nb = boards[i + 1]
            try:
                rm = nb.parse_san(an[i + 1]["san"])
            except (ValueError, KeyError):
                rm = None
            vp = nb.piece_at(rm.to_square) if rm is not None and nb.is_capture(rm) else None
            ap = nb.piece_at(rm.from_square) if rm is not None else None
            pm = boards[i].parse_san(m["san"]) if m.get("san") else None
            if pm is not None and pm.promotion:
                vp = None
            mycap = boards[i].piece_at(pm.to_square) if pm is not None and boards[i].is_capture(pm) else None
            if vp and mycap and VAL[mycap.piece_type] >= VAL[vp.piece_type] - 1:
                vp = None  # an exchange (e.g. queen for queen), not a piece left hanging
            if vp and ap and vp.color == me and VAL[vp.piece_type] >= 5 and m["loss"] >= 5 and \
                    (VAL[ap.piece_type] < VAL[vp.piece_type] - 1 or not nb.is_attacked_by(me, rm.to_square)):
                hung = (vp, ap)
                m = dict(m, cls="blunder", loss=max(m["loss"], 12))
        if m["color"] == mc and (m["cls"] in ("blunder", "mistake") or allowed_mate):
            if allowed_mate and m["cls"] not in ("blunder", "mistake"):
                m = dict(m, cls="blunder", loss=max(m["loss"], 25))
            prev = an[i - 1] if i > 0 else None
            missed = prev is not None and prev["color"] != mc and prev["cls"] in ("blunder", "mistake")
            title = (T["m_missed_title"] if missed else T["m_error_title"]).format(num="", san=L(num(m) + m["san"]), cls=T["cls"][m["cls"]])
            lines = []
            lesson_key = None
            if missed:
                lines.append(T["missed_intro"].format(opp=L(num(prev) + prev["san"])))
            sa_, sb_ = _status(m["eval_before"], me_white, T), _status(m["eval"], me_white, T)
            if sa_ == sb_:
                lines.append(T["worse"].format(st=sa_) + ".")
            else:
                lines.append(T["eval_shift"].format(a=sa_, b=sb_) + ".")
            if hung:
                vp, ap = hung
                he = lang == "he"
                lines.append(T["hung_big"].format(t=T["piece"][vp.piece_type].replace("the ", ""),
                                                  cap=(T["piece"][ap.piece_type] if he else T["piece"][ap.piece_type].replace("the ", "")),
                                                  takes=_g(lang, ap.piece_type, "takes") if he else "",
                                                  fe=("ה" if vp.piece_type in FEM else "") if he else "",
                                                  obj=("ה" if vp.piece_type in FEM else "ו") if he else "") + ".")
            # why the played move is bad: the opponent's best reply
            nxt = an[i + 1] if i + 1 < len(an) else None
            if nxt and nxt.get("pv"):
                # include my move as context, so a simple recapture is not called "winning a piece"
                reply_parts = _explain_line(boards[i], [m["san"]] + list(nxt["pv"]), me, lang, "reply", context=1)
                reply_parts = [q for q in reply_parts if _key_of(q, lang) != "trade"]
                sb = _self_block(boards[i], m["san"], list(nxt["pv"]), me, lang)
                if sb:
                    reply_parts = [sb] + reply_parts[:1]
                for q in reply_parts:
                    lk = _LESSON.get(_key_of(q, lang))
                    if lk and not lesson_key:
                        lesson_key = lk
                reply = _cover(boards[i + 1], nxt["pv"], reply_parts)
                txt = T["why_bad"].format(san=L(m["san"]), reply=reply)
                txt += " " + (_join(reply_parts, lang) if reply_parts else T["why_quiet"]) + "."
                lines.append(txt)
            # what was better
            if m.get("pv"):
                best_parts = _explain_line(before, m["pv"], me, lang, "mine")
                if len(best_parts) > 1:
                    best_parts = [q for q in best_parts if _key_of(q, lang) != "trade"] or best_parts[:1]
                txt = T["better"].format(best=_cover(before, m["pv"], best_parts))
                if not best_parts:
                    cr = _check_replies(before, m["pv"], me, lang)
                    if cr:
                        best_parts = [cr]
                if not best_parts:
                    hint = _endgame_hint(before, m["pv"][0], m["san"], me)
                    if hint:
                        best_parts = [T[hint]]
                if best_parts:
                    txt = txt[:-1] + ": " + _join(best_parts, lang) + "."
                lines.append(txt)
                best_lk = next((_LESSON.get(_key_of(q, lang)) for q in best_parts if _LESSON.get(_key_of(q, lang))), None)
                if best_lk and (missed or not lesson_key):
                    lesson_key = best_lk
            if hung:
                lesson_key = "free"
            if lesson_key == "endgame" and not (before.pieces(chess.ROOK, chess.WHITE) or before.pieces(chess.ROOK, chess.BLACK)):
                lesson_key = "endgame_k"     # no rooks left: don't talk about an active rook
            lines.append(T["lesson"].format(x=T["L"][lesson_key or "quiet"]))
            lines = [x.replace("!.", "!") for x in lines]
            if lang == "en":
                lines = [_cap(x) for x in lines]
            best0 = m.get("best_uci") or ((m.get("pv") or [None])[0])
            prevk = next((k for k in reversed(moments) if k["kind"] != "good"), None)
            if prevk and best0 and prevk.get("best0") == best0 and m["ply"] - prevk["last_ply"] <= 4 and not hung:
                # the same best move was available again: one moment, not a repeat of the same text
                prevk["again"].append(L(num(m) + m["san"]))
                prevk["loss"] = max(prevk["loss"], m["loss"])
                prevk["last_ply"] = m["ply"]
                continue
            moments.append({"ply": m["ply"], "kind": "missed" if missed else "error", "loss": m["loss"], "title": title, "lines": lines,
                            "best_uci": m.get("best_uci"), "tags": m.get("tags", []), "best0": best0, "last_ply": m["ply"], "again": []})
        elif m["color"] == mc and m["cls"] == "brilliant":
            mv_b = chess.Move.from_uci(m["uci"])
            pc = before.piece_at(mv_b.from_square)
            # the piece really left for the taking may be another one (19.Nd5 leaves the queen on c6)
            b_after = before.copy(stack=False); b_after.push(mv_b)
            hang = [q for q, x in b_after.piece_map().items() if x.color == before.turn and q != mv_b.to_square
                    and x.piece_type not in (chess.PAWN, chess.KING) and b_after.is_attacked_by(not before.turn, q)
                    and not b_after.is_attacked_by(before.turn, q)]
            if hang and not (b_after.is_attacked_by(not before.turn, mv_b.to_square) and not b_after.is_attacked_by(before.turn, mv_b.to_square)):
                pc = b_after.piece_at(max(hang, key=lambda q: VAL[b_after.piece_type_at(q)]))
            pv = an[i + 1].get("pv") if i + 1 < len(an) else None
            line = _numbered(boards[i + 1], pv or [], 6) if pv else L(num(m) + m["san"])
            it = (("אותה" if pc and pc.piece_type in FEM else "אותו") if lang == "he" else "it")
            lines = [T["brill"].format(p=(T["piece"][pc.piece_type] if pc else ""), it=it, line=line) + "."]
            moments.append({"ply": m["ply"], "kind": "good", "brilliant": True, "loss": 15, "title": T["m_brill_title"].format(san=L(num(m) + m["san"])),
                            "lines": lines, "tags": []})
        elif m["color"] != mc and m["cls"] in ("blunder", "mistake"):
            nxt = an[i + 1] if i + 1 < len(an) else None
            if nxt and nxt["cls"] in ("best", "ok", "excellent", "book", "great", "brilliant") and nxt.get("pv"):
                # the opponent erred and I punished it - worth a positive note
                parts = _explain_line(boards[i + 1], nxt["pv"], me, lang, "mine")
                if not parts:                    # no material to win yet - maybe the point is the king walk
                    kw = _king_walk(boards[i + 1], nxt["pv"], lang)
                    parts = [kw] if kw else parts
                lines = [T["opp_intro"].format(san=L(num(m) + m["san"]), best=_cover(boards[i + 1], nxt["pv"], parts))
                         + (" " + _join(parts, lang) + "." if parts else ""),
                         T["you_found" if nxt["pv"][0] == nxt["san"] else "you_found_alt"].format(san=L(num(nxt) + nxt["san"]))]
                su = _setup_move(an, i, mc)
                if su:
                    lines.append(T["setup_line"].format(prev=L(num(su) + su["san"]), san=L(num(nxt) + nxt["san"])))
                moments.append({"ply": m["ply"], "kind": "good", "loss": m["loss"] * 0.6, "opp": True,
                                "title": T["m_opp_title"].format(num="", san=L(num(m) + m["san"])), "lines": lines, "tags": []})
    # a brilliant answer to an opponent's mistake: one moment - the mistake explains WHY the brilliant move works
    for b_ in [k for k in moments if k.get("brilliant")]:
        o_ = next((k for k in moments if k.get("opp") and k["ply"] == b_["ply"] - 1), None)
        if o_:
            b_["lines"] = o_["lines"][:1] + b_["lines"]
            moments.remove(o_)
    for k in moments:
        k.pop("opp", None)
        k["lines"] = [x.replace("!.", "!") for x in k["lines"]]
        if k.get("again"):
            ag = k["again"]
            mv = (ag[0] if len(ag) == 1 else ", ".join(ag[:-1]) + (" ו־" if lang == "he" else " and ") + ag[-1])
            k["lines"].insert(len(k["lines"]) - 1, T["same_again"].format(moves=(("במהלך " if len(ag) == 1 else "במהלכים ") if lang == "he" else ("on move " if len(ag) == 1 else "on moves ")) + mv))
        for f in ("best0", "last_ply", "again"):
            k.pop(f, None)
    # rank by lost winning chances, but also by the size of the swing, so big mistakes
    # in already difficult positions are not hidden
    def weight(k):
        m = an[k["ply"] - 1]
        swing = abs(max(-1500, min(1500, m["eval"])) - max(-1500, min(1500, m["eval_before"])))
        w = k["loss"] + min(swing, 800) / 40
        if k["kind"] != "good" and (m["eval_before"] if me_white else -m["eval_before"]) <= -500:
            w *= 0.3             # the game was already lost here: the moves that lost it matter more
        return w
    errs_ = [k for k in moments if k["kind"] != "good"]
    mine = sorted(errs_, key=lambda x: -weight(x))[:6]
    # the move that turned the game must always be explained
    top = max(errs_, key=lambda k: k["loss"], default=None)
    if top is not None and top not in mine:
        mine = mine[:5] + [top]
    brill = [k for k in moments if k.get("brilliant")]
    good = sorted([k for k in moments if k["kind"] == "good" and not k.get("brilliant")], key=lambda x: -weight(x))[:2]
    key = sorted(mine + good + brill, key=lambda x: x["ply"])

    # ---------------- opening habits (first 12 of my moves)
    opening = []
    moved_count, first_queen, castled_at = {}, None, None
    track = {}   # square -> original square of the piece standing there
    b = chess.Board(start_fen)
    for s in chess.SQUARES:
        if b.piece_at(s):
            track[s] = s
    my_moves = 0
    for i, m in enumerate(an):
        mv = chess.Move.from_uci(m["uci"])
        bb = boards[i]
        origin = track.get(mv.from_square, mv.from_square)
        if bb.is_castling(mv):
            rook_from = chess.H1 if mv.to_square in (chess.G1,) else chess.A1 if mv.to_square == chess.C1 else chess.H8 if mv.to_square == chess.G8 else chess.A8
            rook_to = {chess.G1: chess.F1, chess.C1: chess.D1, chess.G8: chess.F8, chess.C8: chess.D8}[mv.to_square]
            track[rook_to] = track.pop(rook_from, rook_from)
        track.pop(mv.to_square, None)
        track[mv.to_square] = origin
        track.pop(mv.from_square, None)
        if m["color"] != mc:
            continue
        my_moves += 1
        p = bb.piece_at(mv.from_square)
        if bb.is_castling(mv) and castled_at is None:
            castled_at = (m["ply"] + 1) // 2
        if my_moves <= 12 and p and p.piece_type != chess.PAWN and not bb.is_castling(mv) and not bb.is_capture(mv) \
                and not bb.is_attacked_by(not bb.turn, mv.from_square) and not bb.is_check():   # running from an attack or blocking a check is forced
            moved_count.setdefault(origin, []).append(L(num(m) + m["san"]))
        if p and p.piece_type == chess.QUEEN and first_queen is None and my_moves <= 6 and not bb.is_capture(mv):
            first_queen = (m["ply"] + 1) // 2
    for origin, lst in moved_count.items():
        if len(lst) >= 3:
            ptype = chess.Board(start_fen).piece_type_at(origin)
            opening.append(T["op_same_piece"].format(p=(T["piece"][ptype] if lang == "en" else T["piece"][ptype]).replace("the ", "") if lang == "en" else T["piece"][ptype],
                                                       n=len(lst), moves=", ".join(lst)))
    # undeveloped minor pieces after my 12th move
    if len([m for m in an if m["color"] == mc]) >= 12:
        idx = [k for k, m in enumerate(an) if m["color"] == mc][11]
        bb = boards[idx + 1]
        home = ([chess.B1, chess.G1, chess.C1, chess.F1] if me_white else [chess.B8, chess.G8, chess.C8, chess.F8])
        still = [s for s in home if bb.piece_at(s) and bb.piece_at(s).color == me and bb.piece_at(s).piece_type in (chess.KNIGHT, chess.BISHOP)]
        rook_home = [chess.A1] if me_white else [chess.A8]
        still += [s for s in rook_home if bb.piece_at(s) and bb.piece_at(s).piece_type == chess.ROOK and bb.piece_at(s).color == me]
        if len(still) >= 2:
            opening.append(T["op_undeveloped"].format(n=len(still), list=", ".join(
                (T["piece"][bb.piece_at(s).piece_type] if lang == "he" else T["piece"][bb.piece_at(s).piece_type]) + " " + L(chess.square_name(s)) for s in still)))
    if first_queen:
        # queens traded a few moves later (5.Qxd4 ... 7...Qxe5) - the queen never became a target
        kq = min(len(boards) - 1, (first_queen + 3) * 2)
        if any(pc.piece_type == chess.QUEEN for pc in boards[kq].piece_map().values()):
            opening.append(T["op_early_queen"].format(n=first_queen))
    if castled_at is None and len(an) >= 30:
        opening.append(T["op_no_castle"])
    if not opening:
        opening.append(T["op_good"] if castled_at is None or castled_at <= 12 else T["op_castle_ok"].format(n=castled_at))

    # ---------------- king safety: pawn moves in front of my castled king
    king_notes = []
    shield_moves = []
    castled_side = None
    for i, m in enumerate(an):
        if m["color"] != mc:
            continue
        bb = boards[i]
        mv = chess.Move.from_uci(m["uci"])
        if bb.is_castling(mv):
            castled_side = "k" if chess.square_file(mv.to_square) == 6 else "q"
            continue
        if castled_side and bb.piece_type_at(mv.from_square) == chess.PAWN and not bb.is_capture(mv):
            f = chess.square_file(mv.from_square)
            files = (5, 6, 7) if castled_side == "k" else (0, 1, 2)
            if f in files and len(boards[i].piece_map()) > 14 and boards[i].pieces(chess.QUEEN, not me) and m.get("loss", 0) >= 3:
                shield_moves.append((L(num(m) + m["san"]), m["loss"]))
    if len(shield_moves) >= 2 or any(l >= 10 for _, l in shield_moves):
        king_notes.append(T["king_pawns"].format(moves=", ".join(s for s, _ in shield_moves)))

    # ---------------- summary
    summ = game_row.get("summary") or {}
    mine, theirs = summ.get(mc, {}), summ.get("b" if mc == "w" else "w", {})
    res = game_row.get("my_result")
    head = {"win": T["sum_result_win"], "loss": T["sum_result_loss"], "draw": T["sum_result_draw"]}.get(res, "")
    summary = []
    if mine and theirs:
        summary.append((head + ". " if head else "") + T["sum_acc"].format(a=mine.get("accuracy"), b=theirs.get("accuracy")))
    errs = [m for m in an if m["color"] == mc]
    worst = max(errs, key=lambda m: m["loss"]) if errs else None
    band = lambda cp: (1 if cp >= 300 else -1 if cp <= -300 else 0) if me_white else (1 if -cp >= 300 else -1 if -cp <= -300 else 0)
    if worst and worst["loss"] >= 10 and band(worst["eval_before"]) != band(worst["eval"]):
        summary.append(T["sum_turn"].format(num="", san=L(num(worst) + worst["san"]),
                                            before=_status(worst["eval_before"], me_white, T), after=_status(worst["eval"], me_white, T)))
    elif res != "win":                 # in a win the opponent's mistakes below tell the story
        summary.append(T["sum_clean"])
    # 3. name every opponent mistake, so the count matches what the player can find
    opp_list = [L(num(m) + m["san"]) for m in an if m["color"] != mc and m.get("cls") in ("blunder", "mistake", "miss")]
    opp_errs = len(opp_list) if opp_list else ((theirs.get("blunder", 0) + theirs.get("mistake", 0)) if theirs else 0)
    if res == "win":
        if opp_errs:
            summary.append(T["sum_win_errs_1" if opp_errs == 1 else "sum_win_errs"].format(n=opp_errs, moves=(" (" + ", ".join(opp_list) + ")" if opp_list else "")))
        # the opponent blunder I punished the most
        best_p = None
        for i, m in enumerate(an[:-1]):
            nx = an[i + 1]
            if m["color"] != mc and m["cls"] == "blunder" and nx["cls"] in ("best", "ok", "excellent", "great", "brilliant") and nx.get("pv"):
                kind, val = _line_outcome(boards[i + 1], nx["pv"], me, lang)
                if kind == "mat" and val >= 2 and (best_p is None or val > best_p[2]):
                    best_p = (m, nx, val)
        if best_p:
            m, nx, val = best_p
            mv_ = chess.Move.from_uci(nx["uci"])
            capt = boards[an.index(nx)].piece_at(mv_.to_square)
            if capt:
                g = T["piece_a"][capt.piece_type]
            else:
                g = T["gain_names"].get(val) or (f"כ־{val} נקודות חומר" if lang == "he" else f"about {val} points of material")
            su = _setup_move(an, an.index(m), mc)
            if su:
                summary.append(T["sum_punished_setup"].format(prev=L(num(su) + su["san"]), opp=L(num(m) + m["san"]), san=L(num(nx) + nx["san"]), gain=g))
            else:
                summary.append(T["sum_punished"].format(opp=L(num(m) + m["san"]), san=L(num(nx) + nx["san"]), gain=g))
        last = an[-1]
        if last["color"] == mc and boards[-1].is_checkmate():
            back = _is_backrank(boards[-1])
            summary.append(T["sum_finish_mate"].format(san=L(num(last) + last["san"])) + (" " + T["backrank"] + "." if back else ""))
    elif opp_errs >= 2:
        summary.append(T["sum_opp_missed"].format(n=opp_errs))
    fast = []
    sgn_me = 1 if me_white else -1
    for i, m in enumerate(an):
        pv = m.get("pv") or []
        if m["color"] != mc or not pv or pv[0] == m["san"] or not pv[-1].endswith("#") or len(pv) > 5:
            continue
        if sgn_me * m["eval_before"] < 9900:
            continue
        d0 = 10000 - abs(m["eval_before"])
        d1 = 10000 - abs(m["eval"]) if sgn_me * m["eval"] >= 9900 else 999
        if d1 <= d0:
            continue
        fast.append(T["fm_item"].format(san=L(num(m) + m["san"]), k=(len(pv) + 1) // 2, line=_numbered(boards[i], pv, len(pv))))
    if fast:
        summary.append(T["sum_faster_mate"].format(lst="; ".join(fast[:3])))

    # ---------------- lessons
    tags = {}
    for m in an:
        if m["color"] == mc and m["cls"] in ("blunder", "mistake"):
            for t in m.get("tags", []):
                tags[t] = tags.get(t, 0) + 1
    lessons = []
    if tags.get("hung_piece") or tags.get("allowed_fork"):
        lessons.append(T["ls_hung"])
    if tags.get("missed_fork") or tags.get("allowed_fork"):
        lessons.append(T["ls_fork"])
    if any(k["kind"] == "missed" for k in key):
        lessons.append(T["ls_missed"])
    if any("pin" in " ".join(k["lines"]).lower() or "מרתק" in " ".join(k["lines"]) for k in key):
        lessons.append(T["ls_pin"])
    if tags.get("missed_mate") or tags.get("missed_check") or tags.get("allowed_mate") or fast:
        lessons.append(T["ls_mate"])
    if king_notes:
        lessons.append(T["ls_king"])
    if any(o in opening for o in []) or len([o for o in opening if o not in (T["op_good"],)]) >= 2:
        lessons.append(T["ls_opening"])
    if not lessons:
        lessons.append(T["ls_default"])
    seen = set(); lessons = [x for x in lessons if not (x in seen or seen.add(x))][:4]

    return {"summary_title": T["sum_title"], "summary": summary, "moments": key,
            "opening_title": T["op_title"], "opening": opening,
            "king_title": T["king_title"], "king": king_notes,
            "lessons_title": T["lessons_title"], "lessons": lessons}

def move_reason(game_row, ply, lang="he"):
    """Short explanation for one move (used in the move card)."""
    rep = report(game_row, lang)
    for k in rep.get("moments", []):
        if k["ply"] == ply:
            return k
    return None
