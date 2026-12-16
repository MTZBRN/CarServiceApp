# Járműadatok beolvasása – helyi próba

A program egy vagy két képből (JPEG, PNG, WebP), illetve PDF-ből olvas ki
ellenőrizendő mezőket. Nem kapcsolódik az alkalmazáshoz vagy adatbázishoz.
Csak saját, megbízható, fiktív vagy véglegesen kitakart tesztanyaggal
használd, elkülönített helyi környezetben. A kimenet tartalmazhat azonosítókat.
Ne naplózd, dokumentumot ne tegyél a repóba. A fájlok a helyükön maradnak.

Linux, Python 3.10+, Pillow 10+, ReportLab 4 (teszt), DejaVu Sans, Poppler
(pdfinfo, pdftotext, pdftoppm), Tesseract 5 angol nyelvi csomaggal.
A magyar nyelvi csomag opcionális. A parancsokat ebből a könyvtárból futtasd.

    python -m unittest -v
    python test_scan.py
    python scan.py /tmp/elol.jpg /tmp/hatul.jpg
    python scan.py /tmp/minta.pdf --lang hun+eng

A teszt egyszerű feliratokat generál memóriában. A mérés 8 elvárt mezőt
hasonlít pontos érték szerint, két Tesseract oldalszegmentálási móddal
(6 egy szövegblokk, 11 szétszórt szöveg). A memóriaérték a legnagyobb
gyerekfolyamat csúcsértéke Linuxon, nem a teljes szolgáltatás memóriaigénye.

A PDF oldalanként legfeljebb egy feldolgozási utat használ. Ha a
szövegrétegben van értelmezhető mező, a részben képként tárolt további
mezők kimaradhatnak. Legfeljebb 4 oldal/PDF, 12 MB/fájl és 24 MP/kép.
A felismerés soron belüli címke–érték párokra és szokásos magyar rendszámokra
készült. A döntéskorrekció ±8 fokig próbálkozik. Valódi okmányelrendezés,
tükröződés, perspektíva és magyar OCR még nincs hitelesítve.

Minden jelöltet ellenőrizni kell, a formailag helyes VIN is hibás lehet.
Az invalid mezők hibás formátumot, a conflicts eltérő jelölteket mutat.
B nem az évjárat, P.5 nem feltétlenül motorkód, D.2 és D.3 külön marad.
Hiányzó mezőből nem következtetünk. Ez nem feltöltési végpont.

## Kísérleti magyar előlap

További függőségek: NumPy és SciPy. A CLI álló fotón a bal oldali bordó
jelölések ritmusát keresi. Találat esetén a hu-front útvonal csak a becsült
műszaki mezőket olvassa, három kontrasztváltozattal, rögzített PSM 6 módban.
A manualCheck lista a hiányzó vagy különösen bizonytalan mezőket jelzi.
Az egyező olvasatok is tévedhetnek. Minden mezőt kézzel kell ellenőrizni.
A year külön nyomtatott gyártási év. A sablon egyetlen elrendezésből
indul ki, érzékeny a méretre, forgatásra és perspektívára. Ha nincs találat,
az általános teljes képes OCR fut. A PDF útvonal nem használja ezt a sablont.

Ha a színes címkesor nem azonosítható, a program a kontrasztos P.1–P.3
sorra és a bal oldali jelölésekre is keres. Ezen a tartalék útvonalon
négy OCR-olvasat készül két felbontásban. Ellentmondó érvényes értékek
esetén a mező üres marad. A VIN és a P.5 itt mindig kézi ellenőrzést
igényel, nem adunk rájuk jelöltet. Az üres D.3-at nem pótoljuk a D.2-ből.
A képek és eredeti azonosítók nem részei a teszteknek.
