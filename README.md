# ShahmatAnalyst

**המאמן האישי שלך לשחמט** – תוכנה חינמית לווינדוס שמנתחת את המשחקים שלך מ־Chess.com ומ־Lichess ומסבירה אותם כמו מאמן.

*A free Windows program that analyses your Chess.com and Lichess games with Stockfish and explains them like a coach.*

## מה יש בתוכנה
- **סנכרון משחקים** מ־Chess.com ומ־Lichess לפי שם המשתמש שלך.
- **ניתוח עם Stockfish** במחשב שלך, בלי אינטרנט ובלי תשלום.
- **מאמן מילולי**: מסביר כל טעות במילים – למה המהלך לא טוב, מה היה עדיף, וכלל אחד לזכור.
- **ניתוח משחק** עם חיצים, גרף הערכה, ומעבר על הרגעים החשובים צעד אחרי צעד.
- **שחק עם המאמן**: משחק נגד Stockfish ברמה שבוחרים (600–2400), והמאמן עוצר אותך לפני טעות.
- **לוח ניתוח** עם ספריית פתיחות (המשחקים שלך, מאסטרים, Lichess) ומנוע בזמן אמת.
- **הקמת עמדה**, **הדפוסים שלי** (סטטיסטיקה), עברית ואנגלית, ערכות לוח וכלים.

## התקנה
1. מורידים את `ShahmatAnalyst-Setup.exe` מהעמוד [Releases](../../releases/latest).
2. מריצים. אם ווינדוס מציג "Windows הגן על המחשב שלך" – לוחצים **מידע נוסף** ← **הפעל בכל זאת**
   (התוכנה לא חתומה דיגיטלית, זה הכל).
3. בהפעלה הראשונה אשף קצר מבקש שפה ושם משתמש, ומוריד את Stockfish.

דרישות: Windows 10 או 11, חיבור לאינטרנט בהפעלה הראשונה.

## בנייה מהקוד
צריך Python 3.12 ו־[Inno Setup](https://jrsoftware.org/isinfo.php) (בשביל קובץ ההתקנה).
מריצים `build.bat` – הוא מתקין את מה שצריך, בונה את התוכנה ל־`dist\ShahmatAnalyst\` ואת ההתקנה ל־`dist\ShahmatAnalyst-Setup.exe`.
אפשר גם להריץ ישירות: `py -3.12 shahmatanalyst.py`.

## רישיון
ShahmatAnalyst היא תוכנה חופשית תחת **GNU GPL v3** (ראו `LICENSE`).
רכיבים של אחרים ורישיונותיהם מפורטים ב־`LICENSES.txt` (Stockfish, python-chess, pywebview, ערכות כלים מ־Lichess ועוד).

ShahmatAnalyst לא קשורה ל־Chess.com, ל־Lichess או ל־ChessBase.
