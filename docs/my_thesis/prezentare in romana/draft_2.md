# Prezentare în română: articolul 1 și teza (draft 2)

Cum se citește:
- Textul între ghilimele „…" este de spus cu voce tare.
- După fiecare afirmație stă sursa ei: `[P1:104]` = articolul 1, rândul 104; `[CH06:333]` = capitolul 6 al tezei; `[V810]` = jurnalul de decizii; `[S7]` = sursa 7 din lista de la capătul documentului.
- Ce nu am putut confirma este scris explicit, în secțiunea 10.

## 1. Prezentarea de 5 minute

### 1.1 Imaginea (60 s)

„Imaginați-vă o autostradă cu trei benzi, pe care intră mașini de pe două bretele de acces. Între un sfert și jumătate dintre mașini sunt automatizate și conectate."

„Fiecare mașină automatizată păstrează față de mașina din față o distanță măsurată în timp. Intervalul este timpul de care ar avea nevoie mașina automatizată, la viteza ei, ca să ajungă în locul unde se află acum spatele mașinii din față. Îl pot comanda la 0,8, 1,0, 1,2 sau 1,6 secunde. La 100 km/h, 0,8 secunde înseamnă circa 22 de metri, iar 1,6 secunde circa 44 de metri."

„Cu un interval scurt, mașinile merg mai strâns, deci pe aceeași bandă trec mai multe mașini pe oră. Cu un interval lung, golurile dintre mașini sunt mai mari, iar mașinile care vin de pe bretea au loc să intre. La intrări, cele două cerințe se contrazic. Întrebarea este cine alege intervalul și când."

„O mașină automatizată scurtează intervalul numai în spatele altei mașini automatizate, aflată la cel mult 150 de metri. Altfel păstrează intervalul implicit de 1,6 secunde."

**Notă: ce înseamnă „interval de 0,8 sau 1,6 secunde", dacă mi se cer lămuriri**

- **Definiția.** Intervalul este distanța liberă până la mașina din față, împărțită la viteza mașinii automatizate. Distanța liberă se măsoară de la spatele mașinii din față la fața mașinii automatizate (ISO 15622:2018, termenii 3.4 și 3.8) `[S20]`. Formularea din text, „timpul de care ar avea nevoie mașina automatizată ca să ajungă unde este acum spatele mașinii din față”, este aceeași definiție, spusă în cuvinte.
- **În metri.** Distanța crește cu viteza, intervalul rămâne același:

| Viteză | 0,8 s | 1,6 s |
|---|---|---|
| 50 km/h | circa 11 m | circa 22 m |
| 100 km/h | circa 22 m | circa 44 m |

  Rândul de 100 km/h este din articol `[P1:104]`. Rândul de 50 km/h este calculul meu (viteza în m/s înmulțită cu intervalul). În model se adaugă 2,5 m, distanța la oprire, iar distanța păstrată efectiv este mai mare decât cea dorită `[P1:98-104]`.
- **De ce „mai multe mașini".** Este vorba de câte mașini trec pe oră printr-un punct al unei benzi. Un șir neîntrerupt de mașini automatizate ar însemna circa 1.950 de vehicule pe oră la 1,6 s și circa 3.440 la 0,8 s. Este aritmetică pe parametrii modelului, nu un rezultat simulat `[CH05:162-168]`. Regula generală: capacitatea unei benzi este mai mică decât inversul intervalului `[S29]`.
- **De ce aceste valori.** 0,8 s este intervalul minim admis de standardul pentru pilotul automat adaptiv `[S20]`. 1,6 s coincide cu intervalul minim cerut de Regulamentul ONU 157 la 60 km/h `[S21]`. Detalii în secțiunea 3.2.
- **Cât de repede se schimbă.** Fiecare mașină decide la 10 secunde, iar intervalul aplicat crește cu cel mult 0,2 secunde pe secundă `[P1:114, P1:124]`.

Surse: două bretele cu o bandă, la 3,5 km și 5,0 km `[P1:74]`; cele patru niveluri `[P1:110]`; regula celor 150 m `[P1:114]`; ponderea de 25-50 % `[P1:153-159]`.

### 1.2 Concursul (45 s)

„Am pus față în față patru feluri de a alege intervalul. Primul: nimeni nu alege, fiecare mașină rămâne la 1,6 secunde. Al doilea: trei reguli scrise de mână, de tipul «dacă traficul din față este lent, mărește intervalul». Al treilea: un selector care, la fiecare 30 de secunde, alege regula pe care o estimează ca fiind cea mai ieftină. Al patrulea: o rețea neuronală care a învățat prin încercare și eroare în simulator. Toate au rulat pe aceleași 500 de situații de trafic, pe care niciunul nu le mai văzuse."

„Măsurile, statistica și pragurile le-am fixat în codul de analiză înainte de aceste rulări."

De știut dacă se merge mai departe:
- Sunt 15 variante în comparație: lipsa controlului, trei reguli (LA, ZR1, ZR2), selectorul predictiv (PRS) și două antrenări ale rețelei (LP-F și LP-R), fiecare repetată de cinci ori `[P1:153-159, P1:193]`.
- Regulile sunt transferate: au fost reglate pentru alt punct de funcționare și nu au fost reglate din nou pentru acest test `[P1:165]`.
- „Fixat dinainte" înseamnă: înainte de rulările testului, dar după ce rezultatele unui studiu anterior cu aceleași politici și reguli erau cunoscute. Dovada este codul de analiză, salvat înainte de rulări. Nimic nu a fost înregistrat la o terță parte `[P1:241, P1:357]`.

### 1.3 Rezultatul (45 s)

„Fiecare controler a redus întârzierea cu 16 până la 18 la sută față de lipsa controlului. Rețeaua învățată nu a avut o întârziere mai mare cu peste 1 la sută față de niciunul dintre celelalte patru controlere. Diferența este în cât de aproape merg mașinile una de alta: cu rețeaua învățată, mersul prea aproape de mașina din față a fost cu 10 până la 13 la sută mai redus decât cu oricare regulă. Deci rețeaua nu este mai rapidă. Dă aceeași întârziere, cu mai puțin mers la distanță mică."

Ce înseamnă cele două măsuri:
- **Întârzierea:** timpul pierdut de toate vehiculele, inclusiv de cele care așteaptă să intre, față de mersul la 100 km/h, în vehicul-secunde `[P1:201]`.
- **Mersul prea aproape:** secundele în care un vehicul se apropie de cel din față, pe aceeași bandă, cu un timp până la coliziune sub 3 secunde. Este un indicator de risc, nu un număr de accidente `[P1:202]`.
- **Condițiile principale:** întârziere mai mare cu cel mult 1 % și mers prea aproape mai mic cu cel puțin 5 %, cu intervalul de încredere peste zero `[P1:236]`. Diferențele de întârziere măsurate au fost între +0,3 și +1,0 % `[P1:251]`.

### 1.4 Limitele (30 s)

„Articolul își spune limitele. Avantajul nu s-a păstrat la cererea cea mai mare și nici când doar 10 până la 20 la sută dintre mașini sunt automatizate. Niciun controler nu a avut clar mai puțin mers prea aproape decât lipsa controlului. Și rezultatul a fost observat pe un singur drum simulat: cu benzi de accelerare de 600 de metri în loc de 295, rețeaua nu a mai avut niciun avantaj față de cea mai bună regulă."

| Limită | Ce spune articolul | Sursă |
|---|---|---|
| Cerere mare | La o cerere medie de 5.500-6.000 veh/h, condiția de întârziere a picat față de trei din cele patru controlere | `[P1:312]` |
| O antrenare la cerere mică | LP-R a picat și la 4.500-5.000 veh/h | `[P1:312]` |
| Puține mașini automatizate | La 10-20 %, condițiile au ținut față de un singur controler din patru | `[P1:329, P1:335]` |
| Față de lipsa controlului | Niciun controler nu a avut clar mai puțin mers prea aproape | `[P1:360]` |
| Alt drum | Cu benzi de 600 m, „niciun avantaj pe nicio măsură" față de cea mai bună regulă a acelei verificări | `[P1:352]` |
| Statutul hărții | Partea pe subseturi este descriptivă, fără corecție pentru comparații multiple | `[P1:308]` |

### 1.5 Inovația (45 s)

Textul de spus este în secțiunea 2.3.

### 1.6 Problema datelor (60 s)

„Toate acestea sunt într-un simulator, pe un drum proiectat de mine. După știința mea, nu există nicio autostradă pe care un sfert până la jumătate dintre mașini să fie automatizate și să primească comenzi de interval. Datele de care are nevoie acest controler nu au fost înregistrate niciodată."

„Într-o linie anterioară de lucru am încercat să construiesc un model al unui drum real: 22 de zile înregistrate pe autostrada U.S. 169 de lângă Minneapolis, trei încercări. De fiecare dată modelul a picat o verificare pe care o fixasem dinainte. Am încercat și cu traiectorii filmate pe două autostrăzi din California. Comparația nu a putut decide nimic."

Detaliile sunt în secțiunea 6.

### 1.7 Cele două întrebări (40 s)

„Prima: poate fi trimis articolul așa cum este, cu un singur rezultat, pe un drum sintetic, cu limitele declarate?"

„A doua: teza se sprijină pe un drum sintetic, ales ca atare. Fiecare afirmație este scrisă sub forma «dacă traficul se comportă ca în acest model, atunci…». Pune acest lucru în pericol susținerea? Dacă da, care este minimul de care ar avea nevoie comisia?"

Formularea tezei, de folosit dacă se discută: „un model sintetic prin alegere, cu o comparație cu date de teren care nu a putut decide și una care nu a fost făcută" `[CH04:121]`. Teza spune și că „fără date de teren" ar fi un rezumat greșit al proiectului `[CH04:80]`.

## 2. Inovația

### 2.1 Ce nu este nou

| Element | Lucrare anterioară | Ce face |
|---|---|---|
| Interval ales prin învățare, pentru fiecare mașină | Das și Won, SAINT-ACC `[S35]` | Alege distanța fiecărei mașini dintr-un set discret (1-25 m), în fiecare secundă, în SUMO, pe autostradă cu bretele |
| Interval de timp pe niveluri, pentru fiecare mașină | Jang et al., testul cu 100 de mașini pe I-24 `[S36]` | Controlerul dă fiecărei mașini o viteză și un nivel de interval de 1, 2 sau 3 bare (aproximativ 1,2, 1,5 și 2,0 s) |
| Comparație cu o regulă pe același actuator | Das și Won, D-ACC `[S37]` | Compară cu strategia de interval a lui Manolis et al. `[S33]`, pe viteză și debit |
| PPO cu o rețea comună și critic centralizat | Yu et al. `[S5]` | Standard în învățarea cu mai mulți agenți |
| Lecția „avantajul învățat poate ține de simulator" | Whiteson et al. `[S11]` | Supraadaptarea la mediu este cunoscută din 2011 |

Algoritmul a fost ales intenționat standard: „un braț DRL vanilla corect: un algoritm standard (PPO)" (ADR-001:7). Construcția controlerului nu este contribuția.

### 2.2 Ce nu am găsit în literatură

1. **Comparația făcută așa.** O politică învățată pusă lângă trei reguli, un selector predictiv și lipsa controlului, pe aceleași 500 de scenarii noi, cu măsurile și pragurile fixate în cod înainte de rulări, și cu rezultatul formulat ca „mai puțin mers prea aproape la aceeași întârziere". SAINT-ACC are obiectivul de siguranță plus eficiență, D-ACC are comparația cu o regulă, dar nicio lucrare găsită nu le are pe amândouă `[V812]`.
2. **Trei detalii de construcție**, pentru care căutarea nu a găsit un precedent apropiat `[V812]`:
   - fiecare mașină decide pe ceasul ei, la 10 s de la decizia ei anterioară (lucrările citite decid pentru toate mașinile deodată, la 1-2,5 s);
   - o mașină care iese din rețea nu este tratată ca sfârșit de episod: valoarea ei este estimată mai departe, deci ieșirea nici nu aduce, nici nu costă;
   - comanda de interval se aplică doar în spatele unei mașini automatizate, la cel mult 150 m.
3. **Harta cu pierderi.** Articolul arată și unde avantajul dispare, nu doar unde există.

Trei rezerve, de spus dacă sunt întrebat:
- Căutarea nu a fost sistematică: 9 interogări, 19 pagini; trei lucrări citite în text, restul ca rezumate `[V812]`. Corect este „nu am găsit", nu „nu există".
- Nu am nicio rulare care să arate că cele trei detalii contează pentru rezultat. Variantele de rețetă încercate au ieșit fără efect (V590-V665).
- Regula celor 150 m și limita de schimbare a intervalului sunt comune tuturor controlerelor comparate, deci nu pot explica diferența dintre rețea și reguli.

### 2.3 Textul de spus (circa 60 s)

„Noutatea nu este un actuator nou și nici un algoritm nou. Intervalul ales prin învățare pentru fiecare mașină există deja: SAINT-ACC în 2021 și testul cu 100 de mașini de pe Interstate 24. Algoritmul meu este un PPO standard, ales așa intenționat. Ce nu am găsit în literatură este comparația făcută astfel: rețeaua învățată lângă trei reguli scrise de mână, un selector predictiv și lipsa controlului, pe aceleași 500 de scenarii noi, cu măsurile și pragurile fixate în cod înainte de rulări. Rezultatul este o hartă de funcționare: la aceeași întârziere, rețeaua merge cu 10 până la 13 la sută mai puțin prea aproape de mașina din față, iar harta arată și unde pierde acest avantaj. Ce poate ataca o comisie este generalitatea: un singur drum sintetic. De aceea fiecare afirmație are limita scrisă lângă ea. Căutarea mea nu a fost sistematică, deci spun «nu am găsit», nu «nu există»."

### 2.4 Ce nu trebuie spus

- **„Controlul per mașină este nou."** Nu este (SAINT-ACC, Jang et al.).
- **„Protocol preînregistrat."** Articolul spune că nimic nu a fost înregistrat la o terță parte `[P1:241]`.
- **„Hartă completă."** Sursele spun „harta de funcționare", descriptivă `[CH06:612-616]`.
- **„Al doilea articol arată că avantajul dispare la 600 m."** Al doilea articol este încă un schelet. Pentru LP-F și LP-R, verificarea pe 40 de scenarii a găsit „niciun câștig și niciun rău pe nicio măsură" `[V664, P1:352]`.

## 3. Noțiuni: mașina

### 3.1 Automatizată și conectată, nu autonomă

„Le numesc mașini automatizate și conectate, nu autonome, din trei motive."

1. **Legea europeană definește «vehiculul automatizat».** Este un vehicul construit să se deplaseze singur pentru anumite perioade, fără supravegherea continuă a șoferului, dar la care intervenția șoferului este încă așteptată sau cerută. Definiția este în Regulamentul (UE) 2019/2144, art. 3 pct. 21 `[S24]`. Același articol definește separat „vehiculul complet automatizat" (pct. 22).
2. **Regulamentul de omologare folosește același cuvânt.** Regulamentul ONU nr. 157 se numește „Automated Lane Keeping Systems" (ALKS) `[S21]`. UNECE l-a prezentat ca primul regulament internațional obligatoriu pentru automatizarea „de nivel 3" `[S22]`.
3. **Standardul SAE J3016 recomandă evitarea termenului «autonom»** pentru sisteme care depind de comunicație: acestea „ar trebui considerate cooperative, nu autonome" (secțiunea 7.1.1) `[S23]`. Mașinile din model depind de comunicație.

De știut:
- Definiția europeană folosește ea însăși cuvântul „autonomously" pentru modul de deplasare. Argumentul este despre numele categoriei de vehicul, nu despre interzicerea cuvântului.
- În model, mașinile automatizate schimbă și banda, cu modelul de schimbare a benzii al simulatorului `[P1:92, CH05:123]`. Nu este corect să spun că automatizează doar menținerea benzii și urmărirea.
- Articolul și teza spun „automated cars". „Conectate" descrie corect modelul (ipoteza A4), dar nu apare în titlu.
- Termenul din literatură este CAV, *connected and automated vehicles* `[S38]`.

### 3.2 Ce înseamnă un interval de X secunde

„Intervalul este timpul în care mașina automatizată ar parcurge, la viteza ei, distanța liberă până la mașina din față. La 100 km/h, 0,8 secunde înseamnă 22 de metri, iar 1,6 secunde înseamnă 44 de metri."

| Întrebare | Răspuns | Sursă |
|---|---|---|
| Definiția | Intervalul de timp (time gap) = distanța liberă împărțită la viteza vehiculului. Distanța liberă se măsoară de la spatele vehiculului din față la fața vehiculului propriu | ISO 15622:2018, termenii 3.4 și 3.8 `[S20]` |
| Diferența față de „headway" | Headway-ul include lungimea unui vehicul; intervalul se măsoară de la spatele unuia la fața următorului | `[S30]` |
| În modelul meu | Distanța dorită la viteză constantă este 2,5 m + viteza × intervalul; la 100 km/h partea comandată este 22 m la 0,8 s și 44 m la 1,6 s | `[P1:98-104]` |
| De ce contează pentru debit | Capacitatea unei benzi este mărginită de inversul intervalului: C < 1/T | Kesting, Treiber și Helbing `[S29]` |
| Cât ar însemna la mine | Circa 1.950 veh/h la 1,6 s și 3.440 veh/h la 0,8 s, pentru un șir neîntrerupt. Este aritmetică pe parametrii modelului, nu un rezultat simulat | `[CH05:162-168]` |

Cum se compară nivelurile mele cu normele:

| Normă | Ce spune | Legătura cu modelul |
|---|---|---|
| ISO 15622:2018, 6.2.3.1 `[S20]` | Intervalul minim al unui pilot automat adaptiv trebuie să fie de cel puțin 0,8 s. Trebuie să existe cel puțin o setare între 1,5 și 2,2 s | Nivelurile mele, 0,8-1,6 s, sunt în acest domeniu |
| Regulamentul ONU 157, 5.2.3.3 `[S21]` | Interval minim pe viteze: 1,0 s la 7,2 km/h, crescând până la 1,6 s la 60 km/h | Valoarea mea implicită, 1,6 s, coincide cu valoarea de la 60 km/h |
| Regulamentul ONU 157, seria 01 de amendamente `[S21]` | Viteza maximă urcă de la 60 la 130 km/h. Peste 60 km/h se aplică distanțele minime din țara de operare | Regulamentul nu dă valori de interval peste 60 km/h |
| Testul PATH cu șoferi `[S27]` | Sistemul cooperativ oferea setări de 0,6-1,1 s, cel obișnuit de 1,1-2,2 s. Șoferii au folosit 0,6 s în 55 % din timp | Intervalele sub 1,1 s sunt asociate cu comunicația între vehicule |

Sursa valorii implicite de 1,6 s lipsește încă din articol `[P1:94]`, dar codul o numește: rândul de 60 km/h al Regulamentului ONU 157, folosit ca valoare provizorie la viteze mai mari (`v5b2/freeway/vehicles.py:54`). Vezi răspunsul din secțiunea 7.

### 3.3 Cele două legături radio

| Legătură | Ce transmite în model | Sursă |
|---|---|---|
| Drum → mașină (vehicul-infrastructură) | vitezele medii pe tronsoane de 200 m și numărul de vehicule de pe benzile de accelerare | articolul 1, secțiunea de model |
| Mașină → mașină (V2V) | dacă mașina din față este automatizată, până la 150 m | `[P1:114]` |

- **C-ITS** are definiție legală: sisteme de transport inteligente care permit utilizatorilor să interacționeze și să coopereze prin schimb de mesaje securizate (Directiva (UE) 2023/2661) `[S25]`.
- **Intervale scurte numai între mașini care comunică:** acesta este conceptul numit CACC, pilot automat adaptiv cooperativ. Comunicația permite vehiculelor să-și urmeze predecesorii „cu precizie mai mare, răspuns mai rapid și distanțe mai mici" `[S28]`.
- **Tehnologia radio:** articolul nu alege una. Presupune comunicație ideală și declară acest lucru ca limită. În practică există două familii: ITS-G5, definită de ETSI EN 302 663 pe baza IEEE 802.11, și cea celulară, introdusă de 3GPP în Release 14, cu interfața PC5 `[S26]`.

## 4. Noțiuni: învățarea

### 4.1 Ce este învățarea prin întărire

„Este o metodă prin care un sistem învață să ia decizii încercând. Ia o decizie, mediul răspunde, sistemul primește o notă, apoi își schimbă comportamentul ca să adune note mai mari. Nimeni nu îi arată răspunsul corect."

- Manualul de referință spune același lucru: cel care învață „nu i se spune ce acțiuni să ia, ci trebuie să descopere care acțiuni aduc cea mai mare recompensă, încercându-le". Informația primită „evaluează acțiunile luate, nu instruiește dând acțiunile corecte" (Sutton și Barto, p. 1 și p. 25) `[S1]`.
- În română circulă trei forme: „învățare prin întărire" (UBB, UPB), „învățare prin recompensă" (UPB, UT Cluj) și „învățare cu întărire" (TU Iași) `[S39]`. Folosesc „învățare prin întărire" și dau termenul englez o dată.

**De ce nu învățare din exemple?** „Pentru că nu există exemple cu intervalul corect. Nimeni nu știe care este intervalul bun în fiecare situație. Pot doar să măsor ce s-a întâmplat după decizie."

### 4.2 Termenii, la mine

| Termen | Definiția din manual `[S1]` | La mine |
|---|---|---|
| Agent | cel care învață și decide | fiecare mașină automatizată |
| Mediu | tot ce este în afara agentului | simulatorul, cu drumul și toate vehiculele |
| Observație | ce vede agentul din starea mediului | cele 16 numere pe care le vede mașina |
| Acțiune | alegerea agentului | unul din patru intervale: 1,6, 1,2, 1,0 sau 0,8 s |
| Recompensă | un număr pe care agentul caută să-l maximizeze în timp | nota calculată la fiecare 5 s |
| Episod | o porțiune a interacțiunii, de la început la sfârșit | o rulare: 300 s de încălzire și 1.500 s de trafic |

### 4.3 Recompensa mea

„Este un număr care spune cât de bine a ieșit. Formula am fixat-o înainte de antrenare. Se calculează la fiecare 5 secunde, iar mașina primește media dintre două decizii ale ei." `[CH06:295]`

| Parte | Efect asupra notei |
|---|---|
| Viteza mașinii, viteza medie pe tronsonul ei de 200 m, debitul | o cresc |
| Timp până la coliziune sub 3 s sau frânare de 3 m/s² ori mai tare, la mașină și la cea din spatele ei | o scad mult (pondere 10) |
| Partea comună tuturor mașinilor: cât din cerere trece de a doua intrare, viteza medie, numărul de vehicule din rețea | o cresc sau o scad pentru toate |
| Un vehicul ajunge mai aproape de cel din față decât distanța minimă | o scade mult (pondere 10) |
| Schimbarea intervalului | o scade puțin (pondere 0,01) |

Despre praguri, din literatură:
- Timpul până la coliziune este definit de Hayward ca timpul necesar pentru ca două vehicule să se ciocnească dacă își păstrează viteza și traiectoria `[S31]`. Hayward propune pragul de 1 s. Modelul SSAM al FHWA folosește implicit 1,5 s `[S32]`. Pragul meu de 3 s este o alegere a proiectului; pentru el nu am o sursă verificată.
- Astfel de măsuri sunt indicatori de siguranță, „alții decât frecvența reală a accidentelor" `[S32]`.

### 4.4 Algoritmul: PPO

„Am folosit proximal policy optimisation, pe scurt PPO. Are două rețele. Una alege intervalul. A doua estimează cât de bună este situația și este folosită doar la antrenare. După fiecare rundă compar ce s-a întâmplat cu ce se aștepta a doua rețea. Deciziile care au ieșit mai bine decât se aștepta devin mai probabile. «Proximal» înseamnă că fiecare ajustare este limitată la un pas mic, ca o rundă proastă să nu strice ce s-a învățat."

- Lucrarea originală: Schulman et al., 2017 `[S2]`. Obiectivul cu raport de probabilități limitat este „o estimare pesimistă" a performanței. Autorii dau ca exemplu limita ε = 0,2, valoarea folosită și de mine. Ei descriu metoda ca având stabilitatea metodelor cu regiune de încredere, fiind „mult mai simplu de implementat".
- Estimarea avantajului (cât de bine a ieșit față de așteptare) folosește metoda GAE, cu un parametru λ care face un compromis între eroare sistematică și dispersie `[S3]`.

**De ce PPO?**
- Proiectul cere un algoritm standard, ca rezultatul să nu depindă de un algoritm special: „un braț DRL vanilla corect" (ADR-001:7; alegerea este consemnată în V17).
- PPO este un algoritm „omniprezent" și „o bază de comparație puternică" în învățarea cooperativă cu mai mulți agenți (Yu et al., NeurIPS 2022) `[S5]`.
- Acțiunile mele sunt discrete, iar PPO le acceptă direct (documentația Stable-Baselines3) `[S4]`.

**Ai comparat cu alți algoritmi?** „Nu. Am făcut un singur test preliminar cu un alt algoritm, ARS: a verificat dacă se poate estima o direcție de îmbunătățire pornind de la politica PPO. Nu s-a putut, la 20 de scenarii pereche, și testul s-a oprit acolo." `[V810]`

**De ce o singură rețea pentru toate mașinile?** „Toate mașinile automatizate sunt de același fel și fiecare decide din ce vede ea. Numărul lor se schimbă tot timpul. Cu o singură rețea, experiența fiecărei mașini o antrenează pe aceeași." Procedeul se numește partajarea parametrilor: toate politicile sunt reprezentate de o singură rețea `[S6]`.

**De ce a doua rețea vede mai mult?** Rețeaua care alege vede 16 numere locale. Cea care evaluează vede în plus 10 numere despre rețeaua de drumuri. Este schema „antrenare centralizată, execuție descentralizată": criticul primește informație suplimentară, iar actorul are acces doar la informație locală `[S7]`.

**Mașinile cooperează?** „Nu negociază între ele. Fiecare decide singură, din măsurători proprii și din câteva valori transmise de la marginea drumului. Cooperarea vine din notă: o parte din ea este comună tuturor."

**De ce «deep»?** „Pentru că regula este o rețea neuronală cu straturi ascunse. A mea este mică: două straturi de câte 64 de unități. Cele două rețele au împreună 11.461 de parametri."

## 5. Antrenarea și testul

| Setare | Valoare | Sursă |
|---|---|---|
| Antrenări | două configurații (LP-F și LP-R), fiecare rulată de cinci ori cu alte numere aleatoare de pornire | `[P1:120]` |
| Medii în paralel | 3 | fișierele de configurare ale rulărilor |
| Runde de ajustare | 500, adică 1.500 de episoade pentru fiecare rulare | `[CH06:333]` |
| Decizii în antrenare | circa 176 de milioane pentru fiecare configurație | `[CH06:388]`, jurnalele rulărilor |
| Cerere în antrenare | constantă pe episod, unul din șapte niveluri între 4.500 și 6.000 veh/h | articolul 1, secțiunea de model |
| Perturbare | trasă la fiecare episod: o reducere temporară a limitei de viteză; fără perturbare cu probabilitatea de o treime | `[CH06:330]` |
| Pondere mașini automatizate | fixă 37,5 % la LP-F; trasă între 25 și 50 % la LP-R | `[P1:153-159]` |
| Rata de învățare | 3·10⁻⁴ (aceeași cu valoarea implicită din Stable-Baselines3) | cod; `[S4]` |
| Limita pasului de ajustare | 0,2 | cod; `[S2]` |
| Factor de discount | 0,933 la fiecare decizie de 10 s | `[P1:124, CH06:327]` |

**Ce este factorul de discount?** „Spune cât contează notele viitoare față de cele de acum. La mine, o notă primită peste 100 de secunde contează cam jumătate." Calculul: 0,933 la puterea 10 ≈ 0,5. Manualul: rata de discount „determină valoarea prezentă a recompenselor viitoare" `[S1]`.

**Cum explorează?** „La antrenare, rețeaua alege intervalul la întâmplare, după probabilitățile ei, deci încearcă și variante mai slabe. La test alege întotdeauna varianta cea mai probabilă." Este practica descrisă în documentația Stable-Baselines3 `[S4]`.

**De ce cinci rulări?** „Rezultatele depind de numerele aleatoare de pornire. Cinci rulări arată împrăștierea." Henderson et al.: din cauza dispersiei mari între rulări și semințe aleatoare, „trebuie făcute multe rulări cu semințe diferite" când se compară performanța `[S8]`; la fel Colas et al. `[S9]`. De știut: cele două configurații au fost alese din opt, pe datele unui studiu anterior.

**De unde știi că nu a învățat testul pe de rost?** „Testul folosește 500 de situații generate cu numere aleatoare nefolosite la antrenare. În plus, la test cererea crește sau scade în timpul rulării, lucru pe care politica nu l-a întâlnit la antrenare." Problema este cunoscută: agenții sunt predispuși la supraadaptare, iar remediul propus este evaluarea pe medii nevăzute la antrenare `[S10, S11]`.

## 6. De ce nu date reale

### 6.1 Răspunsul scurt

„Din două motive. Primul: înregistrările reale arată ce s-a întâmplat sub controlul din ziua respectivă, cu șoferi umani. Nu arată ce s-ar fi întâmplat sub o altă comandă, iar un controler care învață are nevoie tocmai de asta. Al doilea: când am încercat să reconstruiesc un drum real din înregistrările lui, modelul nu a reprodus ambuteiajele reale."

### 6.2 Ce spune domeniul

- **Datele înregistrate nu răspund la «ce-ar fi fost dacă».** Învățarea din date deja înregistrate cere ipoteze despre ce s-ar întâmpla dacă agentul ar acționa altfel decât în date. Dificultatea fundamentală este deplasarea de distribuție (Levine et al., 2020) `[S13]`.
- **Simularea este calea acceptată pentru acest tip de cercetare.** Microsimulatoarele de trafic sunt „larg acceptate în comunitatea de inginerie a transporturilor ca o etapă premergătoare acceptabilă evaluării empirice" (Wu et al., Flow) `[S14]`. Seturile de referință pentru trafic mixt sunt definite pe scenarii de simulare (Vinitsky et al., CoRL 2018) `[S15]`. Simulatorul folosit, SUMO, este open-source și are lucrare de referință `[S16]`.
- **Dar fără calibrare nu pot face afirmații despre un drum real.** Ghidul FHWA: fără calibrare, analistul nu are nicio garanție că modelul prezice corect performanța sistemului `[S19]`. De aceea afirmațiile mele sunt condiționate: „dacă traficul se comportă ca în acest model".

### 6.3 Ce am încercat

- **Autostrada reală (U.S. 169 spre sud, date publice de la detectoarele MnDOT `[S34]`).** A fost o linie anterioară de lucru, despre dozarea accesului și tipare zilnice, nu un model pentru controlerul de interval `[CH09:442-458]`.
  - Încercarea 1: ambuteiajele din model se schimbau când se schimba pasul de simulare.
  - Încercarea 2: modelul nu a reprodus ambuteiajul real în 21 din 22 de zile.
  - Încercarea 3: a trecut la o gâtuire și a picat la cealaltă.
  - Cele 97 de zile păstrate pentru validare nu au fost deschise niciodată.
- **Același model, folosit ca drum de test declarat sintetic.** Dozarea accesului abia putea schimba fluxul de intrare. Criteriul a fost îndeplinit în 1 și în 2 din 12 zile la cele două gâtuiri, fiind necesare 3. Linia a fost închisă.
- **Traiectorii filmate ale intrărilor de pe bretea (setul NGSIM, US 101 și I-80, California `[S34]`).** Comparația a fost consemnată ca neinformativă `[CH04:109]`. Într-un loc, majoritatea mașinilor care intrau erau în cadru mai puțin de cele 10 secunde de care are nevoie măsurătoarea. La I-80, puterea statistică a fost prea mică, iar vitezele din teren abia se suprapuneau cu cele din model.
- **Traiectorii înregistrate, într-o linie mai veche (o marjă de urmărire care se reglează singură).** Metoda a fost validă, dar nu a arătat niciun câștig.

### 6.4 Pentru a doua întrebare

În trecerea în revistă a 107 articole și teze de referință, o numărare după cuvinte-cheie a găsit formulări de tip rețea sintetică, ipotetică sau de referință în 27. Pasajul a fost citit în unsprezece. Detaliile bibliografice sunt încă neverificate, deci nu citez cifrele în scris până nu le verific.

## 7. De ce nu am continuat cu armonizarea vitezei

### 7.1 Răspunsul scurt (circa 45 s)

„Am lăsat armonizarea vitezei din trei motive. Pe modelul cu o scădere de capacitate mare, dar nerealistă, dozarea pe banda principală a câștigat, iar armonizarea nu a trecut pragul de 10 %. Pe celelalte modele nu am obținut o scădere de capacitate verificată ca realistă, iar teoria arată că, fără scădere, controlul vitezei la o gâtuire nu poate îmbunătăți traficul. Pe ultimul model pe care am încercat-o, limitele de viteză date mașinilor automatizate de lângă intrare au redus mersul prea aproape, dar nu au crescut debitul, care era obiectivul. Pe același model, fără scădere de capacitate, un interval de urmărire mai scurt a crescut debitul. De aceea am trecut la interval."

| Afirmația din text | Dovada |
|---|---|
| Dozarea a câștigat pe modelul cu scădere mare | V149: câștigurile din P1 și P1b, de 11-22 %; V255: același model BN4, cu o scădere de circa 42 %, aproape deterministă. Retrase ca afirmații, păstrate ca istoric (V256) |
| Armonizarea nu a trecut pragul de 10 % | V98 a fixat verificarea dinainte: o reducere a întârzierii de cel puțin 10 % în cel puțin o celulă cu incident. V102 și V112: armonizarea nu a trecut-o, pe același model |
| Nicio scădere verificată ca realistă | V255: niciun controler nu a fost testat pe un model cu o scădere de capacitate verificată, pentru că proiectul nu a avut un astfel de model. Detaliile sunt în 7.4 |
| Teoria: fără scădere, fără câștig | Jin și Jin (2015) `[S43]`, pentru o singură gâtuire (vezi 7.3) |
| Limitele de lângă intrare: siguranță da, debit nu | V267, V272; obiectivul fixat: debit și viteză (V268) |
| Intervalul a crescut debitul fără scădere | m32 nu are scădere măsurată (V271); intervalul fix mai scurt: V274; regula V2V realistă: V276 |

### 7.2 Armonizarea vitezei și controlul intervalului

„Armonizarea vitezei comandă viteza vehiculelor, fie prin panouri, fie direct mașinilor conectate, ca să prevină formarea cozii la gâtuire și scăderea de debit care o însoțește. Proiectul meu comandă intervalul de urmărire al mașinilor automatizate, adică distanța pe care o păstrează față de mașina din față la viteza pe care o au deja. Intervalul schimbă direct câte vehicule încap pe bandă și cât de aproape merg ele unele de altele, deci capacitatea și siguranța. Într-un model cu o singură gâtuire, armonizarea nu poate câștiga fără o scădere de capacitate de evitat."

| | Armonizarea vitezei | Controlul intervalului |
|---|---|---|
| Variabila comandată | viteza | intervalul de timp față de mașina din față |
| Canalul | panouri (limite variabile de viteză) sau comenzi către mașinile conectate | comenzi către mașinile automatizate |
| Mecanismul câștigului | reține sau netezește fluxul înaintea gâtuirii, ca să nu se formeze coada | schimbă capacitatea benzii, C < 1/T `[S29]`, și marja față de mașina din față |
| Când câștigă | la o singură gâtuire, numai dacă există o scădere de capacitate `[S43]` | și fără scădere de capacitate (V274, V276) |

De știut: diferența nu este canalul și nici cine execută comanda. Pe m32, proiectul a dat limite de viteză direct mașinilor automatizate, dar numai celor de lângă intrare. A fost un coordonator local, nu o armonizare clasică pe un tronson din amonte (V263-V272). Termenul pentru proiect este „controlul intervalului de urmărire al mașinilor automatizate" `[CH01:29]`. Un control de același tip, aplicat pilotului automat adaptiv pe tronsoane de autostradă, apare la Manolis et al. (2020) `[S33]`. Din această lucrare am citit doar rezumatul.

### 7.3 Mecanismul: scăderea de capacitate

```
Cu scădere:     coadă la gâtuire → debitul scade cu 5-20 % → viteza redusă în amonte previne coada → câștig
Fără scădere:   coadă la gâtuire → debitul nu scade → nimic de prevenit → niciun câștig
```

Literatura dă scăderi realiste de capacitate de 5-20 % `[S29]`. Jin și Jin (2015) au studiat o îngustare de la două benzi la una, controlată prin limite variabile de viteză cu feedback, într-un model cu cozi pe tronsoane și în modelul LWR. Concluzia lor: controlul „nu poate îmbunătăți performanța sistemului fără scădere de capacitate (∆ = 0)", iar reducerea întârzierii crește cu mărimea scăderii `[S43]`.

Limite:
- Rezultatul este pentru o singură gâtuire. Alte mecanisme, cum ar fi o coadă care blochează ieșirile din amonte sau undele stop-and-go, nu sunt acoperite de această sursă. Nu am o sursă verificată pentru ele.
- Citatul a fost verificat în textul arXiv de nota proiectului (`docs/local/research/prior_art_A_v0.md`, C2). Versiunea din revistă nu a fost citită.

### 7.4 Ce am încercat

| Decizie | Model | Ce s-a găsit |
|---|---|---|
| V73 | pilot v5.B | Nicio scădere de capacitate până la 1,5 × capacitatea; debitul de descărcare constant, circa 1.920 veh/h pe bandă |
| V139, V249, V255 | BN4, setarea Flow (IDM) | O scădere de circa 42-54 % (după măsurătoare), nerealist de mare și aproape deterministă: descărcare de circa 900 veh/h, din combinația nodului de îngustare al SUMO cu parametrii IDM din Flow. V249 a atribuit-o pasului de simulare; V255 a corectat cauza |
| V98, V102, V112, V149 | același BN4 | Dozarea pe banda principală a câștigat 11-22 %. Armonizarea vitezei nu a trecut pragul de 10 % în nicio celulă cu incident. În arhivă, limitele de viteză pe BN4 au fost mai rele decât lipsa controlului, iar pe LD3 câștigul posibil a fost de cel mult 4 % (V98) |
| V139, V147, V149, V255 | BN4, Krauss | O scădere de 5-8 %, considerată realistă, apoi retrasă: statistica se baza pe maxime și depindea de pas, iar debitul de descărcare era plafonul nodului SUMO. Nici dozarea constantă, nici cea cu feedback nu au bătut lipsa controlului |
| V144-V145 | zona de lucrări 3→2 | Cu Krauss și EIDM, debitul creștea după formarea cozii. IDM dădea o scădere de 1-5 %, dar cu prea puține ambuteiaje. În limitele setărilor fixate dinainte, SUMO nu a produs o scădere realistă |
| V244 | v199 | Scăderea măsurată nu se distingea de zgomot, iar testul nici nu putea pica. O scădere de până la circa 3 % nu poate fi exclusă |
| V263-V272 | m32 | Nicio scădere măsurată, dar verificarea a fost doar raportată (1-6 episoade pe nivel, fără nul), iar o scădere față de maximul real nu este exclusă (V271). Limite de viteză date celor mai apropiate 6 mașini automatizate de pe drumul principal, fixe sau alese de PPO: mersul prea aproape a scăzut cu până la 58 % (V267), debitul a rămas neschimbat, între −0,1 și +0,3 % (V272). Exploratoriu, fără control al comparațiilor multiple |

Ce rezultă:
- Proiectul nu a avut niciun model cu o scădere de capacitate verificată ca realistă (V255).
- Pe modelul cu scăderea mare, armonizarea a picat, deși dozarea a câștigat. Cauza nu a fost studiată.
- Rezultatele de pe BN4 cu setarea Flow (P1, P1b) sunt retrase ca afirmații și pot apărea doar ca material de metodă (V256). În prezentare, sunt istoric, nu rezultat.
- Nota de literatură a proiectului nu a găsit nicio demonstrație publicată și evaluată de specialiști a unei scăderi de capacitate la o îngustare de bandă în SUMO (`docs/local/research/capacity_drop_lit_v0.md`).

### 7.5 De ce alții au reușit

V150 și V152: au fost studiate 9 teze de doctorat și circa 45 de articole.

- Niciuna nu calibra sau varia scăderea de capacitate, deci nu arată cât de mare era scăderea evitată.
- Linia de la Berkeley folosește geometria BN4. Pe setarea Flow a acestei geometrii, proiectul a măsurat o scădere nerealistă, de circa 42-54 %, aproape deterministă (V139, V255). Succesul lor poate sta, cel puțin în parte, pe acest efect. Este o inferență, nu un fapt dovedit pentru fiecare lucrare. Pentru propria linie din arhivă, V255 a arătat că un câștig de 49 % al rețelei pe BN4 venea din evitarea stării de 900 veh/h.
- Niciuna nu a bătut un controler cu feedback bine reglat la mobilitate. Pe BN4, cea mai bună rețea a egalat ALINEA la 40 % vehicule automatizate, cu schimbările de bandă oprite (Vinitsky et al. 2023, verificat în text în V152).

### 7.6 Ce a urmat

- **De la început, fără panouri (V15).** Sistemul a fost definit ca exclusiv comenzi către mașini; un sistem fără panouri de limite variabile este mai ieftin. Armonizarea a rămas doar ca verificare sau comparație.
- **Fără calibrare pe o scădere de teren (V245).** Varianta de a construi sau calibra un model care să reproducă o scădere de capacitate verificată pe teren a fost respinsă. Proiectul a ales modele sintetice, cu proprietățile fixate înainte de orice rezultat de control. Un model sintetic cu o scădere fixată dinainte nu a fost construit.
- **Linia scăderii de capacitate, închisă pentru SUMO (V254, V256).** Harta după mărimea scăderii (linia A, V246) s-a oprit: nicio variantă încercată (îngustare cu nod sau cu capăt de bandă, IDM sau Krauss) nu a dat o scădere care să nu fie degenerată.
- **Obiectivul: debit și viteză (V268).** După primele rezultate pe m32, ai cerut maximizarea vitezei și a debitului, nu doar a siguranței.
- **Tendința de a încetini (V271).** Algoritmii au învățat să încetinească în loc să păstreze viteza și debitul. Contează mai puțin, pentru că și limitele fixe de viteză, fără rețea, au eșuat la debit (V267-V272).
- **Primul câștig de debit a venit din interval (V273-V276).** Pe același model m32, cu jumătate din mașini automatizate și fără învățare, un interval fix mai scurt a crescut debitul la trecerea intrării cu 8,1 / 9,9 / 12,2 % la 5.300 veh/h, pentru 1,2 / 1,0 / 0,8 s, față de 1,6 s. Toate mașinile automatizate au mers la intervalul fix, inclusiv în spatele oamenilor, deci rezultatul este o limită superioară (V274). Cu regula realistă, intervalul scurt doar în spatele altei mașini automatizate la cel mult 150 m, câștigul a fost de 2,4-7,9 % (V276). Ambele studii au fost exploratorii, iar la 4.600 veh/h mersul prea aproape și frânările la intrare au crescut.
- **Pe modelul benchmark (V382).** Regula fixă de 0,8 s, față de lipsa controlului, la 5.300 veh/h, pe 10 seeds: întârziere mai mică cu 12,8-29,6 % și debit mai mare cu 3,0-4,4 %, toate intervalele de încredere de 95 % excluzând zero (articolul 1, secțiunea 3).

### 7.7 Ce nu trebuie spus

- Nu „armonizarea vitezei nu funcționează". Formularea corectă: „nu am putut arăta câștig de debit pe modelele mele".
- Nu „armonizarea a eșuat pentru că modelele nu aveau scădere de capacitate". Pe BN4 exista o scădere mare, iar armonizarea tot nu a trecut pragul.
- Nu „SUMO nu poate produce o scădere de capacitate". Formularea corectă: „nu am obținut una verificată ca realistă, în setările încercate" (V145, V255).
- Nu „limitele de viteză nu au adus nimic". Pe m32 au redus mersul prea aproape; nu au crescut debitul.
- Nu „panourile nu sunt respectate" ca motiv. Proiectul a încercat și limite de viteză executate de mașini.
- Nu „lucrările altora sunt greșite". Legătura dintre succesul lor și setarea Flow a BN4 este o inferență pentru linia de la Berkeley, nu un fapt dovedit pentru fiecare lucrare.

### 7.8 Întrebări la care trebuie să fii pregătit

**De ce a picat armonizarea pe modelul cu scădere mare?**
„Nu am investigat cauza. Am consemnat rezultatul și am mers mai departe cu dozarea, care câștigase pe același model."

**Limitele de lângă intrare nu sunt armonizare.**
„Corect. Au fost un coordonator local, cu limite date mașinilor automatizate apropiate de intrare. Armonizarea clasică pe un tronson din amonte am testat-o pe BN4, ca verificare fixată dinainte, și nu a trecut pragul."

**De ce nu ați construit un model sintetic cu o scădere de capacitate?**
„Am decis să nu calibrez pe o scădere de teren și să folosesc modele sintetice (V245). Un model sintetic cu o scădere fixată dinainte nu a fost construit; este o limită a proiectului."

**Rezultatele pe m32 sunt solide?**
„Nu. Au fost exploratorii, fără control al comparațiilor multiple. Au servit la alegerea direcției, nu ca rezultat."

## 8. Întrebări incomode

**Învățarea s-a terminat, a convers?**
„Am păstrat politica de după 500 de runde, fără să aleg o rundă intermediară. Toate cele zece rulări au trecut verificarea de colaps fixată în protocol: media notei din ultimele 100 de runde este apropiată de cea din cele 100 dinainte și peste cea din primele 50. Aceasta nu este o dovadă de convergență." `[CH06:333, V600, V634]`
De știut: curbele de antrenare există în fișierele rulărilor, dar nu sunt într-o figură din texte.

**Poți explica de ce rețeaua alege un anumit interval?**
„Nu direct; rețeaua nu se poate citi ca o regulă." Literatura numește astfel de modele „cutii negre" și are un domeniu dedicat, învățarea prin întărire explicabilă `[S12]`. „Al doilea articol studiază pe ce se sprijină avantajul ei."

**Titlul tezei spune «adaptiv». Politica se adaptează?**
„Își adaptează acțiunile la traficul din jur, ca un pilot automat adaptiv. Parametrii ei nu se mai schimbă după antrenare. Nu susțin că se adaptează mai bine decât regulile."

**De ce să am încredere într-un rezultat din simulator?**
„Rezultatul este condiționat de model și îl prezint așa. Simularea este etapa acceptată înaintea testelor de teren `[S14]`. Limita este că modelul nu este calibrat pe un drum real `[S19]`."

**Ați ales rezultatul care vă convine?**
„Măsurile, statistica și pragurile erau în codul de analiză înainte de rulări. Limita, pe care o declar: erau fixate după ce cunoșteam rezultatele unui studiu anterior și nu au fost înregistrate la o terță parte." `[P1:241, P1:357]` Fixarea planului de analiză înainte de a vedea rezultatele este practica recomandată `[S17]`, propusă și pentru studii de simulare `[S18]`.

**De unde vin cei 150 de metri?**
„Este o ipoteză de model: raza în care mașina automatizată află dacă vehiculul din față este tot automatizat și comunică cu el. Nu este distanța la care merge. Distanța la care merge este dată de interval: la 100 km/h, circa 22 m la 0,8 s și circa 44 m la 1,6 s. Nu am testat alte raze."
De știut: valoarea a fost fixată într-un test exploratoriu (V275), fără un motiv consemnat. Articolul o declară ca ipoteza A4 `[P1:90]`. Comanda de interval este activă în circa 12-25 % din timpul tuturor vehiculelor `[CH01:66]`, adică în circa 47 % din timpul mașinilor automatizate (calculat pe rândurile testului, V818).

**Intervalele de 0,8-1,6 s nu încalcă regulile de circulație?**
„Da, în unele țări le-ar încălca, iar teza trebuie să o spună. Standardul pentru pilotul automat adaptiv permite un interval minim de 0,8 s. Regulamentul ONU 157 dă intervale minime doar până la 60 km/h, iar peste această viteză trimite la regulile țării de operare. În Franța, distanța minimă este cea parcursă în două secunde, deci toate nivelurile mele sunt sub ea. În Germania, un interval de 0,8 s la peste 80 km/h intră într-o treaptă de amendă. Modelul meu presupune deci reguli care permit intervale scurte între mașini automatizate care comunică. Aceasta este o ipoteză de scenariu, nu situația legală de azi."

| Instrument | Ce spune | Ca interval | Sursă |
|---|---|---|---|
| ISO 15622:2018, 6.2.3.1 | intervalul minim al pilotului automat adaptiv: cel puțin 0,8 s | ≥ 0,8 s | `[S20]` |
| Regulamentul ONU 157, seria 01, 5.2.3.3 | peste 60 km/h, sistemul respectă distanțele minime din țara de operare | regula națională | `[S21]` |
| Convenția de la Viena, 1968, art. 13(3) | o distanță „suficientă" ca să evite coliziunea dacă vehiculul din față frânează brusc | fără cifră | `[S40]` |
| Germania, StVO §4(1) | distanța trebuie să permită oprirea dacă vehiculul din față frânează brusc | fără cifră | `[S41]` |
| Germania, catalogul de amenzi (BKatV, tabelul 2, nr. 12.5-12.7) | amenzi sub 5/10 din „jumătate din indicația vitezometrului" în metri | amendă sub 0,9 s; 0,8 s este în treapta de 75 € (peste 80 km/h) | `[S41]` |
| Franța, Code de la route, art. R412-12 | distanța parcursă în cel puțin două secunde | ≥ 2,0 s | `[S42]` |
| România, OUG 195/2002 | neverificat: textul nu a putut fi deschis | necunoscut | secțiunea 10 |

Cât de des folosesc controlerele nivelul de 0,8 s (calculat pe cele 500 de scenarii nominale ale testului, în secundele în care comanda este activă; V818):

| Controler | 1,6 s | 1,2 s | 1,0 s | 0,8 s | 0,8 s din tot timpul mașinilor automatizate |
|---|---|---|---|---|---|
| Rețeaua LP-F (5 rulări) | 3 % | 6 % | 9 % | 82 % | 38 % |
| Rețeaua LP-R (5 rulări) | 3 % | 6 % | 10 % | 81 % | 38 % |
| Regula LA | 1 % | 13 % | 7 % | 80 % | 38 % |
| Selectorul PRS | 3 % | 7 % | 9 % | 81 % | 38 % |
| Regula ZR2 | 3 % | 5 % | 18 % | 75 % | 35 % |
| Regula ZR1 | 3 % | 5 % | 48 % | 44 % | 21 % |

„Rețeaua folosește 0,8 s în circa 82 % din timpul în care comanda este activă. Dar la fel fac și regula LA și selectorul, aproape în aceeași proporție. Deci nivelul de 0,8 s nu este specific rețelei: aproape toate controlerele se sprijină pe el. Dacă legea l-ar interzice, întreaga comparație ar trebui rulată din nou, iar rezultatul nu se poate prezice din datele actuale."

De știut: contorul numără nivelul în vigoare, nu alegerile. Secundele de pornire (fiecare mașină începe la 1,6 s) și de trecere între niveluri intră în numărătoare. Este nivelul comandat, nu intervalul aplicat: la creștere, intervalul aplicat urmează cu cel mult 0,2 s pe secundă. Proporțiile aproape egale sugerează că diferența dintre rețea și regula LA vine din momentul și locul în care alege fiecare nivel, nu din cât de des îl alege. Aceasta este o interpretare, nu un rezultat testat.

Atenție: articolul și teza nu discută azi această contradicție. Este o limită care trebuie adăugată în texte.

**Dacă legea nu permite intervale sub 1,6 s, de ce nu armonizarea vitezei? Alți autori au arătat că funcționează.**
„Am încercat-o, în liniile anterioare ale proiectului, și nu a adus câștig de debit pe modelele mele. Pe modelul cu o scădere de capacitate mare, dozarea a câștigat, iar armonizarea nu a trecut pragul. Pe celelalte nu am avut o scădere verificată ca realistă." Argumentele și deciziile sunt în secțiunea 7.

**De unde vine intervalul implicit de 1,6 s?**
„Este intervalul minim din Regulamentul ONU 157 la 60 km/h, cea mai mare viteză pentru care regulamentul dă o valoare. Peste această viteză l-am păstrat ca valoare provizorie."
- Tabelul regulamentului: 1,0 s la 7,2 km/h, 1,2 s la 20 km/h, 1,4 s la 40 km/h, 1,6 s la 60 km/h `[S21]`. Peste 60 km/h, seria 01 de amendamente trimite la regulile țării de operare.
- Codul o spune explicit: `ALKS_TAU = 1.6  # R157 60 km/h row [22], placeholder above` (`v5b2/freeway/vehicles.py:54`).
- Este și setarea de mijloc a pilotului automat obișnuit din testul PATH (1,1, 1,6 și 2,2 s) `[S27]`; intervalele tuturor claselor de vehicule au fost fixate din surse în V173.
- Limita: valoarea este folosită la 100 km/h, unde regulamentul nu o cere.

**Care este viteza maximă?**
„În model, limita este 100 km/h pe toată autostrada. Mașinile automatizate o respectă exact. Șoferii umani au viteze dorite trase dintr-o distribuție măsurată pe autostrăzi britanice, deci unii o depășesc."
De știut: 100 km/h este o presupunere a proiectului, fără sursă (V156; `v5b2/freeway/vehicles.py:27`). Mașinile automatizate respectă limita prin decizia V72, distribuția vitezelor umane vine din V159. Pe autostrăzile reale limita diferă de la o țară la alta.

**De ce nu există un nivel de 1,4 s?**
„A existat într-o variantă mai veche și a adus prea puțin: față de 1,6 s, debitul s-a schimbat cu −0,1 %, +0,4 % și +0,3 % la cele trei cereri testate."
De știut: primul test a folosit 1,6, 1,2, 1,0 și 0,8 s (V273). O variantă cu un interval comun pe zonă a folosit 1,6, 1,4, 1,3 și 1,2 s (V282). Controlul pe fiecare mașină a revenit la primele patru niveluri (V286), fără un motiv explicit în jurnal. Măsurătoarea de mai sus este singurul indiciu.

**De ce aleg controlerele atât de rar 1,6 s?**
„Tabelul nu numără alegerile, ci nivelul în vigoare. Fiecare mașină pornește de la 1,6 s și coboară cu cel mult o treaptă la 10 s, deci îi trebuie cel puțin 20 s până la 0,8 s. Secundele de pornire și de trecere intră în numărătoare. Cele circa 3 % la 1,6 s sunt deci o limită superioară a alegerilor."
- Dovada: regula LA cere numai 1,2 s sau 0,8 s, dar tabelul îi arată 0,6 % la 1,6 s și 6,5 % la 1,0 s. Acestea sunt secunde de pornire și de trecere `[P1:153-159, CH01:67]`.
- Câte secunde sunt alegere și câte sunt pornire nu se poate separa din contoarele salvate; ar cere o urmărire pe mașină.

**Mersul prea aproape înseamnă accidente?**
„Nu. Este un indicator de risc, nu un număr de accidente." `[P1:202, S32]`

## 9. Trasabilitate: sursele

### 9.1 Sursele proiectului

| Prescurtare | Fișier |
|---|---|
| P1 | `docs/my_papers/paper_1/qmd/index.qmd` |
| CHnn | `docs/my_thesis/qmd/chapters/` |
| ADR-001, Vnnn | `docs/local/` (nota de arhitectură și jurnalul de decizii) |

Toate cifrele din acest document despre proiect au fost comparate cu aceste fișiere: 72 de afirmații din draftul 1 erau corecte, 9 imprecise (corectate aici) și niciuna greșită.

### 9.2 Surse academice și norme

Cât a fost citit: **T** = pasajul citat a fost citit în textul sursei; **R** = doar rezumatul sau fișa bibliografică.

| Nr. | Sursă | Citit | Adresă |
|---|---|---|---|
| S1 | Sutton, Barto. *Reinforcement Learning: An Introduction*, ed. a 2-a, MIT Press, 2018 | T | incompleteideas.net/book/RLbook2020.pdf |
| S2 | Schulman, Wolski, Dhariwal, Radford, Klimov. *Proximal Policy Optimization Algorithms*. arXiv:1707.06347, 2017 (preprint) | T | arxiv.org/abs/1707.06347 |
| S3 | Schulman, Moritz, Levine, Jordan, Abbeel. *High-Dimensional Continuous Control Using Generalized Advantage Estimation*. ICLR 2016 | T | arxiv.org/abs/1506.02438 |
| S4 | Raffin, Hill, Gleave, Kanervisto, Ernestus, Dormann. *Stable-Baselines3: Reliable Reinforcement Learning Implementations*. JMLR 22(268), 2021; documentația PPO | T | jmlr.org/papers/v22/20-1364.html |
| S5 | Yu, Velu, Vinitsky, Gao, Wang, Bayen, Wu. *The Surprising Effectiveness of PPO in Cooperative Multi-Agent Games*. NeurIPS 2022 | T | arxiv.org/abs/2103.01955 |
| S6 | Terry, Grammel, Son, Black, Agrawal. *Revisiting Parameter Sharing in Multi-Agent Deep Reinforcement Learning*. arXiv:2005.13625 (preprint) | T | arxiv.org/abs/2005.13625 |
| S7 | Lowe, Wu, Tamar, Harb, Abbeel, Mordatch. *Multi-Agent Actor-Critic for Mixed Cooperative-Competitive Environments*. NIPS 2017 | T | arxiv.org/abs/1706.02275 |
| S8 | Henderson, Islam, Bachman, Pineau, Precup, Meger. *Deep Reinforcement Learning that Matters*. AAAI 2018 | T | arxiv.org/abs/1709.06560 |
| S9 | Colas, Sigaud, Oudeyer. *How Many Random Seeds? Statistical Power Analysis in Deep Reinforcement Learning Experiments*. arXiv:1806.08295, 2018 (preprint) | T | arxiv.org/abs/1806.08295 |
| S10 | Cobbe, Klimov, Hesse, Kim, Schulman. *Quantifying Generalization in Reinforcement Learning*. ICML 2019 | T | arxiv.org/abs/1812.02341 |
| S11 | Whiteson, Tanner, Taylor, Stone. *Protecting against evaluation overfitting in empirical reinforcement learning*. IEEE ADPRL 2011 | T | doi.org/10.1109/ADPRL.2011.5967363 |
| S12 | Puiutta, Veith. *Explainable Reinforcement Learning: A Survey*. Springer LNCS, 2020 | T | arxiv.org/abs/2005.06247 |
| S13 | Levine, Kumar, Tucker, Fu. *Offline Reinforcement Learning: Tutorial, Review, and Perspectives on Open Problems*. arXiv:2005.01643, 2020 (preprint) | T | arxiv.org/abs/2005.01643 |
| S14 | Wu, Kreidieh, Parvate, Vinitsky, Bayen. *Flow: A Modular Learning Framework for Mixed Autonomy Traffic*. IEEE Transactions on Robotics | T | arxiv.org/abs/1710.05465 |
| S15 | Vinitsky et al. *Benchmarks for reinforcement learning in mixed-autonomy traffic*. CoRL 2018, PMLR 87:399-409 | T | proceedings.mlr.press/v87/vinitsky18a.html |
| S16 | Alvarez Lopez et al. *Microscopic Traffic Simulation using SUMO*. IEEE ITSC 2018, pp. 2575-2582 | R | elib.dlr.de/127994 |
| S17 | Nosek, Ebersole, DeHaven, Mellor. *The preregistration revolution*. PNAS 115(11), 2018 | T | doi.org/10.1073/pnas.1708274114 |
| S18 | Siepe, Bartoš, Morris, Boulesteix, Heck, Pawel. *Simulation studies for methodological research in psychology: a standardized template for planning, preregistration, and reporting*. Psychological Methods, 2024 | T | doi.org/10.1037/met0000695 |
| S19 | FHWA. *Traffic Analysis Toolbox Volume III: Guidelines for Applying Traffic Microsimulation Modeling Software, 2019 Update*. FHWA-HOP-18-036 | T | ops.fhwa.dot.gov/publications/fhwahop18036 |
| S20 | ISO 15622:2018, *Adaptive cruise control systems*, ed. a 3-a | T (previzualizarea de 12 pagini) | iso.org |
| S21 | Regulamentul ONU nr. 157 (ALKS), JO L 82, 9.3.2021; seria 01 de amendamente, în vigoare din 4 ianuarie 2023 | T (textul original pe EUR-Lex; seria 01 într-o copie a documentului ONU) | eur-lex.europa.eu, CELEX 42021X0389 |
| S22 | UNECE, comunicat de presă, 24 iunie 2020, despre Regulamentul ALKS | T (copie arhivată) | unece.org |
| S23 | SAE J3016, *Taxonomy and Definitions for Terms Related to Driving Automation Systems for On-Road Motor Vehicles*, revizia aprilie 2021 | T (copie găzduită în afara sae.org) | sae.org |
| S24 | Regulamentul (UE) 2019/2144, art. 3 pct. 21 și 22 | T | eur-lex.europa.eu, CELEX 32019R2144 |
| S25 | Directiva (UE) 2023/2661 (modifică Directiva 2010/40/UE); COM(2016) 766 final | T | eur-lex.europa.eu, CELEX 32023L2661 |
| S26 | ETSI EN 302 663 V1.3.1 (2020-01); 3GPP, „Initial Cellular V2X standard completed", 2016 | T | etsi.org; 3gpp.org |
| S27 | Nowakowski, Shladover, Cody et al. *Cooperative Adaptive Cruise Control: Testing Drivers' Choices of Following Distances*. California PATH, UCB-ITS-PRR-2011-01 | T | escholarship.org/uc/item/8n7871x0 |
| S28 | Shladover, Nowakowski, Lu, Ferlis. *Cooperative Adaptive Cruise Control: Definitions and Operating Concepts*. Transportation Research Record 2489, 2015 | R | TRR |
| S29 | Kesting, Treiber, Helbing. *Enhanced intelligent driver model to access the impact of driving strategies on traffic capacity*. Phil. Trans. R. Soc. A 368, 2010 | T (preprint) | arxiv.org/abs/0912.3613 |
| S30 | Loulizi, Bichiou, Rakha. *Steady-State Car-Following Time Gaps: An Empirical Study Using Naturalistic Driving Data*. Journal of Advanced Transportation, 2019 | T | vtechworks.lib.vt.edu |
| S31 | Hayward. *Near-miss determination through use of a scale of danger*. Highway Research Record 384, 1972 | T (copie arhivată) | onlinepubs.trb.org |
| S32 | Gettman, Pu, Sayed, Shelby. *Surrogate Safety Assessment Model and Validation: Final Report*. FHWA-HRT-08-051, 2008 | T | fhwa.dot.gov/publications/research/safety/08051 |
| S33 | Manolis, Spiliopoulou, Vandorou, Papageorgiou. *Real time adaptive cruise control strategy for motorways*. Transportation Research Part C 115, 2020 | R | doi.org/10.1016/j.trc.2020.102617 |
| S34 | MnDOT, Traffic Data, DataTools; U.S. DOT, *NGSIM Vehicle Trajectories and Supporting Data*, 2016 | T | data.dot.state.mn.us/datatools; doi.org/10.21949/1504477 |
| S35 | Das, Won. *SAINT-ACC*. arXiv:2104.06506 (ICML 2021 după pagina arXiv) | T | arxiv.org/abs/2104.06506 |
| S36 | Jang et al. Testul de teren cu 100 de vehicule pe I-24. arXiv:2402.17050 (preprint) | T | arxiv.org/abs/2402.17050 |
| S37 | Das, Won. *D-ACC*. arXiv:2006.01411 (ICRA 2021 după pagina arXiv) | T | arxiv.org/abs/2006.01411 |
| S38 | Wang, Xie, Huang, Liu. *A review of surrogate safety measures and their applications in connected and automated vehicles safety modeling*. Accident Analysis & Prevention 157, 2021 | R | doi.org/10.1016/j.aap.2021.106157 |
| S39 | Documente universitare românești: rezumat de teză UBB (Kopacz, 2026), rezumat de teză UPB (Nica, 2023), fișe de disciplină UT Cluj și TU Iași (2025-2026) | T | site-urile universităților |
| S40 | Convenția asupra circulației rutiere, Viena, 8 noiembrie 1968, art. 13 (textul original, UNTS vol. 1042) | T | treaties.un.org |
| S41 | Germania: Straßenverkehrs-Ordnung (StVO) §4; Bußgeldkatalog-Verordnung (BKatV), anexa, nr. 12 și tabelul 2 | T | gesetze-im-internet.de/stvo_2013/__4.html; gesetze-im-internet.de/bkatv_2013 |
| S42 | Franța: Code de la route, art. R412-12 | T (prin instrumentul de citire, nu cuvânt cu cuvânt) | legifrance.gouv.fr, LEGIARTI000006842131 |
| S43 | Jin H.-Y., Jin W.-L. *Control of a lane-drop bottleneck through variable speed limits*. Transportation Research Part C 58, 568-584, 2015 (preprint arXiv:1310.2658) | T (în preprint, citatul verificat de nota proiectului `prior_art_A_v0.md`; versiunea din revistă necitită) | doi.org/10.1016/j.trc.2014.08.024; arxiv.org/abs/1310.2658 |

## 10. Ce nu este confirmat

Nu folosi aceste puncte în scris până nu sunt verificate.

| Punct | Stare |
|---|---|
| Han et al. 2022 (Transportation Research Part C 137), pasajul despre explorarea posibilă doar în simulare | Articolul există: Han, Wang, Li, Roncoli, Gao, Liu, *A physics-informed reinforcement learning-based strategy for local and coordinated ramp metering*. Textul nu a putut fi deschis, deci pasajul nu este confirmat. L-am înlocuit în argument cu `[S13]` și `[S14]` |
| Pragul de 3 s pentru timpul până la coliziune | Nicio sursă citită nu îl susține. Minderhoud și Bovy (2001) a fost confirmat doar bibliografic |
| Frânarea de 3 m/s² ca „frânare tare" | Sursa găsită dă 3,4 m/s² ca decelerare confortabilă și 4,5 m/s² ca frânare de urgență (FHWA-HRT-06-033, după AASHTO). Pragul de 3 m/s² este alegerea proiectului |
| „Un vehicul cooperativ revine la interval lung în spatele unuia neechipat", ca afirmație generală | Găsit doar la prototipul PATH, pentru cazul în care un vehicul intră între cele două `[S27]` |
| ALKS = nivelul 3 SAE | Comunicatul UNECE spune „level 3" fără să numească SAE; documentul OICA nu a fost deschis |
| Prescurtarea „V2I" și denumirea „C-V2X" | Nu apar ca atare în sursele deschise (apar „vehicle-to-infrastructure" și „Cellular V2X") |
| Sursa valorii implicite de 1,6 s | Necompletată în articol `[P1:94]`; codul o numește (Regulamentul ONU 157, rândul de 60 km/h), dar textul articolului trebuie completat |
| Viteza maximă de 100 km/h din model | Presupunere a proiectului, fără sursă (V156) |
| „Nicio autostradă cu un sfert până la jumătate mașini automatizate" | Textele spun „după știința autorului" și au o notă de completat cu o sursă `[CH04:48-52, P1:44]` |
| Cele 107 lucrări, 27 de potriviri, 11 citite | Detaliile bibliografice sunt neverificate |
| Anii și revistele unor preprinturi (PPO, Terry et al., Levine et al., Jang et al.) | Citate ca preprinturi arXiv; versiunile publicate nu au fost comparate |
| Codul rutier român (OUG 195/2002, art. 51) și HG 1391/2006 | Textele nu au putut fi deschise; nu știu dacă dau o valoare numerică |
| Textul obligatoriu al seriei 01 a Regulamentului 157 (ECE/TRANS/WP.29/2022/59/Rev.1) | Citit într-o copie a documentului ONU găzduită de un terț; unece.org a refuzat accesul |
| Lucrări despre armonizarea vitezei cu mașini conectate drept executanți | Știu din cunoștințe generale că există; nicio sursă nu a fost verificată pentru acest document |
| Modelul pe care au picat limitele de viteză în arhivă (V98) | Probabil același BN4 cu setarea Flow din P1 și P1b; nu am confirmat în codul arhivei |
| Cauza eșecului armonizării pe BN4 cu scădere mare | Nestudiată |
| Citatele | Sunt traduse de mine din engleză. Verifică formularea originală în sursă înainte de a cita în scris |
