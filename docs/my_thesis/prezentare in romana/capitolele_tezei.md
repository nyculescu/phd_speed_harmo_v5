# Capitolele tezei

*Adaptive driving algorithms for intelligent road traffic systems*, draft de lucru. Titlurile capitolelor sunt traduse din titlurile de lucru în engleză. Descrierile urmează rezumatele de la începutul și de la sfârșitul fiecărui capitol (`docs/my_thesis/qmd/chapters/`).

## Capitolul 1. Introducere

Pune întrebarea tezei: un controler care alege intervalul de urmărire pentru fiecare mașină automatizată în parte, prin reguli scrise de mână sau printr-o politică învățată, face mai bine decât regulile și decât lipsa controlului? Arată de ce sistemul nu poate fi observat pe un drum real. Din cele șase întrebări de cercetare, trei privesc felul în care se judecă un controler învățat fără date de teren, iar trei aplică această judecată unui controler și unui model. Contribuțiile sunt două: un mod de a judeca astfel de afirmații și harta locurilor unde controlerul învățat a fost mai bun, egal sau fără avantaj.

## Capitolul 2. Literatura și fundamentele teoretice

Trece în revistă controlul autostrăzilor prin reguli, feedback și optimizare, controlul învățat și testele lui de teren, mașinile automatizate folosite ca element de acționare și fizica traficului pe care un model trebuie să o reproducă. Reține că în literatură controlul câștigă prin evitarea scăderii de capacitate și că legile simple cu feedback sunt referința pentru orice controler învățat. Trei implementări publice sunt citite din cod și din rezultatele lor stocate, iar pentru ele este fixat un program de replicare, nerulat. Recenzia este orientată, nu sistematică, deci capitolul nu afirmă că vreo întrebare a rămas nestudiată de alții.

## Capitolul 3. Metoda: compararea corectă a învățării cu regulile

Toate controlerele rulează pe aceleași scenarii, iar rezultatul este diferența mediană pe perechi, cu un interval care ține seama și de o altă antrenare cu aceeași rețetă. „Nu mai rău” și „mai bun” sunt definite prin margini fixate dinainte. O linie de lucru se oprește devreme dacă niciun controler reglat nu câștigă 10 % la întârziere față de lipsa controlului. Scenariile sunt separate pe roluri, adversarii sunt aleși printr-o regulă, iar rezultatele finale au fost recalculate cu un cod scris separat. Capitolul prezintă unsprezece cazuri în care o verificare a schimbat o concluzie și spune unde metoda nu a fost respectată.

## Capitolul 4. Dovezi fără date de teren

Răspunde la întrebarea ce poate afirma un studiu de simulare despre un sistem care nu există pe niciun drum. Consemnează datele reale folosite sau încercate: traiectorii înregistrate, într-o linie anterioară; date de detectoare de pe un coridor real, unde calibrarea s-a oprit după propria regulă; o comparație a intrărilor de pe bretea, care nu a fost concludentă. Fiecare rezultat este o afirmație condiționată despre model, iar pasul de la model la drum nu este stabilit. Credibilitatea este inegală: cea mai solidă la reproductibilitate, parțială la măsurare și deschisă la comparația cu traficul real. Capitolul numește măsurătorile de teren care ar decide fiecare rezultat.

## Capitolul 5. Modelul de drum și documentarea lui pentru o utilizare declarată

Descrie autostrada simulată: 6,8 km, trei benzi, două intrări cu benzi de accelerare de 295 m. Comanda de interval are patru niveluri între 0,8 și 1,6 s, este valabilă doar în spatele altei mașini automatizate aflate la cel mult 150 m și se schimbă cu cel mult un nivel la 10 s. Patru componente sunt alegeri proprii, fără comparație de teren, între ele rata de revenire a intervalului și agresivitatea la schimbarea benzii. Modelul este documentat prin 28 de cerințe: 13 îndeplinite, 10 parțial, 3 declarate ca limite și 2 lăsate pentru viitor. Verificarea a eliminat două surse de frânare bruscă pe care măsurile luate o dată pe secundă nu le vedeau. Șoferii din model acceptă la intrare goluri mai lungi decât cei din teren.

## Capitolul 6. Controlul învățat per vehicul față de reguli reglate

Definește regulile, selectorul de reguli și politicile învățate, apoi rezumă lanțul de douăsprezece studii. Pe modelul cu o singură intrare, politicile învățate au egalat intervalul scurt fix. Comparația finală are 500 de scenarii nefolosite înainte, cu 25-50 % mașini automatizate și cerere de 4.500-6.000 veh/h, în total 7.500 de rulări. Pe acest model, politicile învățate au avut cu 9,9-13,1 % mai puțin mers prea aproape decât regulile și selectorul, la o întârziere cu cel mult 1 % mai mare. Avantajul s-a păstrat în cinci din nouă subseturi de scenarii, dar nu la cererea cea mai mare. Față de lipsa controlului, toate controlerele au avut cu 16,5-18,3 % mai puțină întârziere și au frânat mai des peste limita de serviciu.

### Pe înțelesul tuturor: ce vede politica, ce comandă și ce se măsoară

<!-- Sursa: codul modelului (v5b2/freeway/environments.py, train_per_cav.py, evaluate.py) și analiza post hoc fără rulări noi din V836; încă nu este în capitolele qmd. -->

*Această secțiune nu vine din rezumatul capitolului. Adună ce a fost verificat în cod și o analiză a deciziilor politicii, făcută fără simulări noi.*

Pe fiecare mașină automatizată rulează aceeași rețea neuronală mică. La fiecare 10 s, mașina îi dă ce știe despre situația ei, iar rețeaua răspunde cu un nivel de interval.

```
senzorii mașinii + mesaje de pe marginea drumului
        │  16 valori, la fiecare 10 s
        ▼
politica învățată (aceeași rețea pe toate mașinile automatizate)
        │  nivelul dorit: 1,6 / 1,2 / 1,0 / 0,8 s
        ▼
regulile modelului: cel mult un nivel la 10 s, doar în spatele altei mașini automatizate, creștere lentă
        │  intervalul aplicat
        ▼
mașina automatizată: accelerează sau frânează ca să-l păstreze
```

**Ce primește politica**

| Grup | Valori |
|---|---|
| Locul | poziția pe drum, banda, dacă mașina este încă pe bretea |
| Starea proprie | viteza, nivelul de interval de acum |
| Ce vede mașina | distanța până la mașina din față și cât de repede se apropie de ea; dacă mașina din față este automatizată; distanța până la mașina din spate și cât de repede se apropie aceasta |
| Ce primește de la drum | viteza medie pe porțiunea de 200 m în care se află; viteza în zona primei intrări; cât de aproape este cea mai apropiată mașină de pe o bandă de accelerare; câte mașini sunt pe benzile de accelerare |

A 16-a valoare, timpul rămas până la următoarea schimbare, este mereu zero și nu influențează nimic.

**Ce dă politica.** Unul dintre cele patru niveluri de interval. Politica nu comandă viteza, accelerația sau schimbarea benzii.

**Mașina automatizată.** Aplică nivelul primit doar dacă mașina din față este și ea automatizată, se află la cel mult 150 m și este aceeași la două citiri la rând; altfel păstrează 1,6 s. Intervalul poate scădea imediat, dar crește cu cel mult 0,2 s pe secundă. Mașina nu depășește pe dreapta: încetinește lin în spatele unei mașini mai lente de pe banda din stânga. Restul îl face modelul de urmărire al simulatorului: accelerația, frânarea, viteza și schimbarea benzii. Faptul că este automatizată îi permite mașinii automatizate din spatele ei să folosească intervalul scurt.

**Ce se măsoară.** Controlul folosește doar valorile de mai sus. Pentru judecată, fiecare rulare înregistrează:

| Familie | Ce se măsoară |
|---|---|
| Întârziere | secundele pierdute față de mersul cu 100 km/h, inclusiv de mașinile care încă așteaptă să intre; separat pentru fiecare bretea |
| Debit | câte vehicule trec de intrări și câte ajung la capăt |
| Mers prea aproape | secundele în care o mașină ar ajunge în cea din față în mai puțin de 3 s dacă vitezele nu s-ar schimba; la fel sub 2 s și sub 1,5 s |
| Frânare | secundele cu frânare peste 3 m/s², peste limita de serviciu de 4,5 m/s² și peste 7 m/s² |
| Confort și consum | accelerația la pătrat, smucitura, combustibilul |
| La intrări | mașinile oprite la capătul benzilor de accelerare |
| Folosirea comenzii | cât timp a fost activ fiecare nivel, câte schimbări și câte reveniri |

### Reacționează politica la trafic sau ține minte drumul?

Dacă politica ar alege intervalul mai ales după locul în care se află, ar fi o regulă pe zone, doar învățată în loc de scrisă. Dacă îl alege după ce se întâmplă în jurul mașinii, este un control cu feedback.

Testul nu a cerut simulări noi. Cele zece politici din comparația finală au fost aplicate din nou pe 15.448 de decizii înregistrate într-o rulare. Apoi o parte din intrări au fost amestecate între decizii și s-a numărat cât de des se schimbă decizia: interval mai scurt, același sau mai lung.

- Dacă se amestecă doar ce vede mașina, între decizii luate în același loc, pe aceeași bandă și la același nivel, decizia se schimbă în 21-39 % din cazuri. La o politică ce ține minte doar drumul nu s-ar schimba niciodată.
- Locul ajută puțin la ghicirea deciziei. Din nivelul actual singur, decizia se ghicește în 65-80 % din cazuri; cu locul adăugat, în 69-84 %.
- Contează, în ordine: nivelul actual, ce vede mașina, apoi locul. Mesajele de pe marginea drumului contează cel mai puțin.
- În trafic, politica lungește intervalul când merge încet. Sub 30 km/h comandă 0,8 s doar în 34-44 % din timp, peste 60 km/h în 86-87 %. Traficul lent ocupă însă doar 15 % din timpul în care comanda este activă. De aceea, în total, politica pare să aleagă aproape mereu 0,8 s.

Politica este deci un control cu feedback pe situația proprie a mașinii: cât de aproape este mașina din față și dacă este automatizată, cu ce viteză merge, cât de aproape vine mașina din spate. Nu este o regulă pe zone. Regulile reglate cu care a fost comparată folosesc praguri fixe pe viteză (a traficului din față sau proprie), pe loc și pe aglomerarea benzii de accelerare. Niciuna nu citește distanța până la mașina din față sau din spate. Asta dă un conținut concret cuvântului „adaptiv” din capitolul 7.

Limite: deciziile vin dintr-o singură rulare; amestecarea creează și situații care nu apar în trafic; testul nu arată că această reacție produce avantajul de siguranță. Pentru asta ar fi nevoie de rulări în care intrările sunt înghețate.

## Capitolul 7. Învățare sau adaptare?

Întreabă dacă un controler fără politică învățată, care comută între reguli sau le caută după condiția de trafic, face la fel de bine. Selectorul alege la fiecare 30 s, dintre patru reguli, pe cea cu costul prezis cel mai mic pe următoarele cinci minute, fără model de trafic și fără optimizare. Nu s-a deosebit de regulile dintre care alege. Un planificator reglat să comute între reguli a ajuns să nu comute niciodată, iar căutarea regulii potrivite pe condiții de șofer nu a adus un câștig vizibil. Nici variantele rețetei de învățare nu au ajutat, iar hibridul construit pe o regulă a fost mai slab. „Adaptiv” înseamnă aici feedback pe traficul local, nu control adaptiv în sens formal.

## Capitolul 8. Modele perturbate

Rulează controlerele neschimbate pe douăsprezece condiții de stres și pe benzi de accelerare lungite la 600 m. Cele două condiții principale s-au păstrat față de toate controlerele în 8 și în 11 din cele douăsprezece condiții, pentru cele două antrenări. Cu 10-20 % mașini automatizate, câștigul de întârziere al fiecărui controler scade la 2,3-3,2 %. Cu benzile de 600 m, avantajul nu s-a păstrat: el stătea mai ales acolo unde vehiculele se opresc la capătul benzilor scurte. Cele mai multe frânări automate peste 5 m/s² urmează revenirea intervalului la valoarea implicită, de obicei după o intrare în față, iar o revenire mai lentă le elimină în mare parte. Nimic nu a fost reantrenat, deci capitolul nu arată o adaptare mai bună decât a regulilor.

## Capitolul 9. Linii anterioare: unde adaptarea nu a adus câștig

Prezintă șase linii de lucru dinaintea studiului principal:

- o marjă de siguranță care se calibrează singură, pe traiectorii înregistrate;
- o marjă de decizie la semafoare;
- două filtre, de defecte și de incidente, pe o gâtuire simulată;
- un studiu despre câtă informație de incident îi trebuie dozării pe banda principală;
- un test care a arătat că acea gâtuire se descărca mereu la circa 900 de vehicule pe oră, după care patru rezultate au fost retrase;
- un model macroscopic al unui coridor real, oprit de trei ori la propriile verificări.

Niciuna nu a produs o afirmație a tezei, dar împreună au dat mare parte din metodă.

## Capitolul 10. Sinteză și concluzii

Răspunde la întrebările de cercetare, reia contribuțiile și afirmația tezei, cu limitele ei, și numește măsurătorile care ar infirma fiecare rezultat. Trei lucruri rămân deschise fără rulări noi: localizarea avantajului pe secțiuni de drum, închiderea fișei modelului și o recenzie independentă a afirmației. Lucrul viitor are patru puncte: un studiu confirmator față de toate cele 21 de reguli admise, comparațiile cu date de teren, alte geometrii și alte rate de revenire a intervalului.

## Anexe

- **Anexa A. Fișa modelului.** Cele 28 de cerințe, cum a fost verificată fiecare, dovezile și cele 28 de limite numerotate. Fișa este un draft, recenzat automat, nu încă de o persoană din afara proiectului.
- **Anexa B. Lanțul de studii și harta de funcționare.** Cele unsprezece studii dinaintea comparației finale, în ordine, și fiecare celulă a hărții pe cele 500 de scenarii.
- **Anexa C. Condițiile de stres în detaliu.** Ce schimbă fiecare condiție și efectele politicilor învățate. Anexa este descriptivă: nicio celulă nu este un test.
