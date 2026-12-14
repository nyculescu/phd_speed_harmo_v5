- 
    
    ## A. Noțiuni de bază
    
    **Ce este învățarea prin recompensă (reinforcement learning)?**
    „Este o metodă prin care un sistem învață să ia decizii încercând. Ia o decizie, mediul răspunde, sistemul primește o notă, apoi își schimbă comportamentul ca să adune note mai mari. Nimeni nu îi arată răspunsul corect. Asta o deosebește de învățarea din exemple, unde sistemul vede răspunsul corect pentru fiecare caz." În română termenul consacrat este „învățare prin întărire".
    
    **De ce nu învățare din exemple?**
    „Pentru că nu există exemple cu intervalul corect. Nimeni nu știe care este intervalul bun în fiecare situație. Pot doar să măsor ce s-a întâmplat după decizie."
    
    **Ce este o recompensă?**
    „Un număr dat după fiecare decizie, care spune cât de bine a ieșit. Formula am fixat-o eu înainte de antrenare. Fiecare mașină primește o notă la fiecare 5 secunde."
    
    **Ce conține recompensa mea?**
    
    | Parte | Efect asupra notei |
    | --- | --- |
    | Viteza mașinii, viteza medie pe tronsonul ei de 200 m, debitul | o cresc |
    | Timp până la coliziune sub 3 s sau frânare de 3 m/s² ori mai tare, la mașină și la cea din spatele ei | o scad mult (pondere 10) |
    | Parte comună tuturor mașinilor: cât din cerere trece de a doua intrare, viteza medie, numărul de vehicule din rețea | o cresc sau o scad pentru toate |
    | Un vehicul ajunge mai aproape de cel din față decât distanța minimă | o scade mult (pondere 10) |
    | Schimbarea intervalului | o scade puțin (pondere 0,01) |
    
    **Agent, mediu, observație, acțiune, episod?**
    
    | Termen | La mine |
    | --- | --- |
    | Mediu | simulatorul de trafic, cu drumul și toate vehiculele |
    | Agent | fiecare mașină automatizată |
    | Observație | cele 16 numere pe care le vede mașina |
    | Acțiune | unul din patru intervale: 1,6, 1,2, 1,0 sau 0,8 s |
    | Episod | o rulare: 300 s de încălzire și 1.500 s de trafic |
    
    ## B. Algoritmul și de ce l-am ales
    
    **Ce algoritm ai folosit?**
    „Proximal policy optimisation, pe scurt PPO. Are două rețele. Una alege intervalul. A doua estimează cât de bună este situația și este folosită doar la antrenare. După fiecare rundă compar ce s-a întâmplat cu ce se aștepta a doua rețea. Deciziile care au ieșit mai bine decât se aștepta devin mai probabile. «Proximal» înseamnă că fiecare ajustare este limitată la un pas mic, ca o rundă proastă să nu strice ce s-a învățat."
    
    **De ce PPO?**
    Motivele consemnate în proiect (V17, nota de arhitectură a antrenorului):
    
    - Metoda cere un algoritm standard, larg folosit, ca rezultatul să nu depindă de un algoritm exotic.
    - Acțiunile sunt discrete (patru niveluri), iar PPO le tratează direct.
    
    Din cunoștințe generale, nu din jurnal: PPO este considerat stabil și ușor de reglat. Dacă ești întrebat „ai comparat cu alți algoritmi?", răspunsul corect este nu. Explorarea altor familii de algoritmi a fost notată ca intenție (V613) și nu a fost făcută.
    
    **De ce o singură rețea pentru toate mașinile?**
    „Toate mașinile automatizate sunt de același fel și fiecare decide din ce vede ea. Numărul lor se schimbă tot timpul, pentru că intră și ies de pe drum. Cu o singură rețea, experiența fiecărei mașini o antrenează pe aceeași."
    
    **Mașinile cooperează?**
    „Nu negociază între ele. Fiecare decide singură, din măsurători proprii și din câteva valori transmise de la marginea drumului. Cooperarea vine din notă: o parte din ea este comună tuturor."
    
    **De ce „deep"?**
    „Pentru că regula este o rețea neuronală cu straturi ascunse. A mea este mică: două straturi de câte 64 de unități. Cele două rețele au împreună 11.461 de parametri."
    
    ## C. Antrenarea
    
    | Setare | Valoare |
    | --- | --- |
    | Antrenări independente | 5, fiecare cu alte numere aleatoare de pornire |
    | Medii în paralel | 3 |
    | Runde de ajustare | 500, adică 1.500 de episoade pentru fiecare antrenare |
    | Cerere în antrenare | constantă pe episod, unul din șapte niveluri între 4.500 și 6.000 veh/h |
    | Perturbare | în două treimi din episoade, o reducere temporară a limitei de viteză |
    | Pondere mașini automatizate | fixă 37,5 % la o politică; trasă între 25 și 50 % la cealaltă |
    | Rata de învățare | 3·10⁻⁴ |
    | Limita pasului de ajustare (clip) | 0,2 |
    | Factor de discount | 0,933 la fiecare decizie de 10 s |
    
    **Ce este factorul de discount?**
    „Spune cât contează notele viitoare față de cele de acum. La mine, o notă primită peste 100 de secunde contează cam jumătate." Jumătatea este calculul meu: 0,933 la puterea 10 este aproximativ 0,5.
    
    **Cum explorează?**
    „La antrenare, rețeaua alege intervalul la întâmplare, după probabilitățile ei, deci încearcă și variante mai slabe. La test alege întotdeauna varianta cea mai probabilă."
    
    **De ce cinci antrenări?**
    „Rezultatele din reinforcement learning depind de numerele aleatoare de pornire. Cinci antrenări arată împrăștierea." De știut dacă se merge mai departe: cele două politici au fost alese din opt configurații, pe datele unui studiu anterior.
    
    **De unde știi că nu a învățat testul pe de rost?**
    „Testul folosește 500 de situații generate cu numere aleatoare nefolosite la antrenare. În plus, la test cererea crește sau scade în timpul rulării, lucru pe care politica nu l-a întâlnit la antrenare."
    
    ## D. Întrebări incomode
    
    **Învățarea s-a terminat, a convers?**
    Am păstrat politica de după 500 de runde, fără să aleg o rundă intermediară. Nu am găsit, în textele citite acum, o verificare de convergență pentru cele două antrenări finale. Caut-o înainte de întâlnire sau spune că nu ai cifra la tine.
    
    **Poți explica de ce rețeaua alege un anumit interval?**
    „Nu direct; rețeaua nu se poate citi ca o regulă. Al doilea articol studiază pe ce se sprijină avantajul ei."
    
    **Titlul tezei spune «adaptiv». Politica se adaptează?**
    „Își adaptează acțiunile la traficul din jur, ca un pilot automat adaptiv. Parametrii ei nu se mai schimbă după antrenare. Nu susțin că se adaptează mai bine decât regulile."
    
    Sursele sunt secțiunea de model din articolul 1 și secțiunea despre politicile învățate din capitolul 6 al tezei. Lucrarea PPO (Schulman et al., 2017) este citată fără să fi fost citită integral.
    
- Prezentare in romana la primul articol
    
    **1. Imaginea (45 s)**
    
    Imaginați-vă o autostradă pe care intră mașini de pe o bretea de acces. Între un sfert și jumătate dintre mașini sunt automatizate si conectate. Fiecare mașină automatizată urmează mașina din față la un interval de timp pe care îl pot comanda eu, între 0,8 și 1,6 secunde. Un interval scurt lasă să treacă mai multe mașini. Un interval lung lasă loc mașinilor care intră de pe bretea. Întrebarea este cine ar trebui să aleagă intervalul și când. *O mașină automatizată scurtează intervalul numai în spatele altei mașini automatizate cu care comunică. În spatele unui șofer uman păstrează intervalul implicit, mai lung, de 1,6 secunde.*
    
    **2. Concursul (45 s)**
    
    Am comparat trei moduri de a-l alege. Primul este să nu faci nimic: fiecare mașină își păstrează intervalul implicit. Al doilea sunt reguli scrise de mână, de exemplu «dacă traficul din față este lent, mărește intervalul». Al treilea este o rețea neuronală care a învățat prin încercare și eroare în simulator. Le-am testat pe 500 de situații de trafic pe care niciunul nu le mai văzuse. Am fixat modul de punctare înainte de a rula ceva, ca să nu pot alege rezultatul care îmi convine.
    
    **3. Rezultatul (60 s)**
    
    „Fiecare controler a redus întârzierea cu 16 până la 18 la sută față de varianta fără control. Între controlere, întârzierea a fost aceeași, în limita a 1 la sută. Diferența este în cât de aproape merg mașinile una de alta: cu controlerul învățat, mersul prea aproape de mașina din față a fost cu 10 până la 13 la sută mai redus decât cu oricare regulă. Deci controlerul învățat nu este mai rapid. Dă aceeași întârziere, cu mai puțin mers la distanță mică.
    
    Articolul își spune limitele. Rezultatul nu s-a păstrat în traficul cel mai intens și nici când doar 10 până la 20 la sută dintre mașini sunt automatizate. Mersul la distanță mică nu este mai redus decât în varianta fără control. Și a fost observat pe un singur drum simulat: cu o bandă de accelerare mai lungă, avantajul nu s-a mai văzut."
    
    **4. Problema (75 s)**
    
    „Toate acestea sunt într-un simulator, pe un drum proiectat de mine. Nu există nicio autostradă pe care o treime dintre mașini să fie automatizate și să primească comenzi de interval, deci datele de care am nevoie nu au fost înregistrate niciodată.
    
    Am petrecut mult timp încercând să ocolesc această problemă, construind un simulator care imită un drum real, pe care să antrenez. Am luat 22 de zile înregistrate pe o autostradă reală de lângă Minneapolis și am încercat de trei ori să fac un model să le reproducă. De fiecare dată a picat o verificare pe care o fixasem dinainte. Am încercat și cu traiectorii de mașini înregistrate pe autostrăzi americane. Nimic din toate acestea nu mi-a dat o bază de date reale pentru controler."
    
    **5. Cele două întrebări (45 s)**
    
    „Prima: poate fi trimis articolul așa cum este, cu un singur rezultat, pe un drum sintetic, cu limitele declarate?
    
    A doua: toată teza mea se va sprijini pe date sintetice. Fiecare afirmație este scrisă sub forma «dacă traficul se comportă ca în acest model, atunci…». Poate acest lucru să pună în pericol susținerea de anul viitor? Dacă da, care este minimul de care ar avea nevoie comisia?"
    
    6. Inovatia
    
    Politica învățată este pusă lângă trei reguli scrise de mână, un selector predictiv și lipsa controlului, pe aceleași 500 de scenarii noi, cu măsurile și marjele fixate în cod înainte de rulări. Rezultatul este o hartă completă: la aceeași întârziere, politica învățată merge cu 10–13 % mai puțin prea aproape de mașina din față, iar harta arată și unde pierde acest avantaj. A doua lucrare arată de ce depinde avantajul: cu benzi de accelerare de 600 m, el dispare.
    
    7. 
    
    ---
    
    - **„de ce nu a mers?"**
        
        **Răspunsul scurt:** Din două motive. Primul: înregistrările reale conțin doar date cu șoferi umani, sub controlul care funcționa în ziua respectivă. Ele arată ce s-a întâmplat, nu ce s-ar fi întâmplat sub o altă comandă, iar un controler care învață are nevoie tocmai de asta. Al doilea: când am reconstruit un drum real din înregistrările lui, modelul nu a putut reproduce ambuteiajele reale.
        
        **Fapte de sprijin, dacă merge mai departe:**
        
        - **Autostrada reală (U.S. 169 spre sud, date de la detectoare):**
            - Încercarea 1: ambuteiajele din model se schimbau când se schimba pasul de simulare.
            - Încercarea 2: modelul nu a reprodus ambuteiajul real în 21 din 22 de zile.
            - Încercarea 3: a trecut la o gâtuire și a picat la cealaltă.
            - Cele 97 de zile păstrate pentru validare nu au fost deschise niciodată.
        - **Același model, folosit ca drum de test declarat sintetic:** dozarea accesului de pe bretele abia putea schimba fluxul de intrare. Criteriul a fost îndeplinit în 1 și în 2 din 12 zile la cele două gâtuiri, fiind necesare 3, așa că linia a fost închisă.
        - **Traiectorii filmate ale intrărilor de pe bretea (două locuri din California):** într-un loc, majoritatea mașinilor care intrau erau în cadru mai puțin de cele 10 secunde de care are nevoie măsurătoarea. În celălalt erau prea puține cazuri. Comparația a fost consemnată ca neinformativă.
        - **Traiectorii înregistrate, într-o linie mai veche (o marjă de urmărire care se reglează singură):** metoda a fost validă, dar nu a arătat niciun câștig, deci nu a ieșit un articol.
        - **Domeniul spune același lucru:** Han et al. (Transportation Research Part C, 2022) scriu că explorarea este posibilă doar în simulare și că antrenarea pe date istorice din teren nu este fezabilă, pentru că traficul real funcționează sub câteva strategii predefinite. A fost citit doar acel pasaj, nu articolul întreg, deci verifică-l înainte de a-l cita.
        
        **Pentru a doua întrebare:** în trecerea în revistă a 107 articole și teze de referință, o numărare după cuvinte-cheie a găsit formulări de tip rețea sintetică, ipotetică sau de referință (benchmark) în 27. Pasajul a fost citit în unsprezece, între care teze de doctorat de la Berkeley și Toronto. Detaliile bibliografice sunt încă neverificate.
        
    
    ---
    
    - **Masina automatizată și conectata (nu autonoma)**
        
        ## **Mașini automatizate și conectate**
        
        Le numesc mașini **automatizate și conectate**, nu autonome. Folosesc **automatizată** din două motive. Este termenul din regulamentul de omologare și din legislația europeană. Iar standardul SAE J3016, referința domeniului, recomandă să nu se folosească **autonom**, mai ales pentru sisteme care depind de comunicație: pe acelea le numește cooperative. Mașinile mele depind de comunicație, deci sunt automatizate și **conectate**. Masina in proiect sunt de tipul **Automated Lane Keeping System** (ALKS), omologat prin Regulamentul ONU nr. 157 si primesc date prin radio, de la marginea drumului și de la mașina din față. 
        
        **Motivul de domeniu:** mașina automatizează doar o parte din condus: menținerea benzii și urmărirea vehiculului din față pe autostradă. Nu conduce singură oriunde.
        
        ALKS conform UN R157 este încadrat la Level 3 în documentația tehnică OICA prezentată în cadrul UNECE.
        
        !image.png
        
        **Cele două legături radio din modelul tău**
        
        | Legătură | Termen | Ce transmite |
        | --- | --- | --- |
        | Drum → mașină | V2I (vehicul–infrastructură) | vitezele medii pe tronsoane de 200 m și numărul de vehicule de pe benzile de accelerare |
        | Mașină ↔ mașină | V2V (vehicul–vehicul) | dacă mașina din față este automatizată, până la 150 m |
        
        Împreună se numesc V2X, iar în Europa ansamblul poartă numele C-ITS (sisteme de transport inteligente cooperative). Termenul din literatură pentru astfel de vehicule este CAV, *connected and automated vehicles*, adică exact „automatizate și conectate".
        
        **De ce contează conexiunea pentru rezultat**
        
        Intervalul comandat se aplică doar când mașina urmează o altă mașină automatizată, aflată la cel mult 150 de metri. Altfel rămâne la intervalul implicit de 1,6 secunde. Intervalele scurte sunt deci permise doar între două mașini care comunică. Acesta este conceptul numit CACC, pilot automat adaptiv cooperativ.
        
        **Dacă întreabă ce tehnologie radio**
        
        Articolul nu alege una. Presupune o comunicație ideală, fără întârzieri și fără pierderi, și declară acest lucru ca limită. În practică există două familii: una bazată pe Wi-Fi, numită ITS-G5 în Europa, și una celulară, numită C-V2X.
        
        Două precizări:
        
        - **Termenul din texte:** articolul și teza spun doar „automated cars", nu „connected and automated". „Conectate" descrie corect modelul (ipoteza A4 din articol), dar nu apare în titlu sau în rezumat.
        - **Ce este din cunoștințe generale:** cele două familii radio și termenii V2X, C-ITS, CAV și CACC nu vin din jurnalul proiectului. Verifică-le înainte de a le cita în scris. La fel și faptul că standardul SAE J3016 descurajează termenul „autonomous".
    - Ce inseamna intervalul de X,X secunde intre masini?