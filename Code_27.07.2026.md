#### **Question 27.07.2026 :** 

##### अब सबसे पहले ये करिये कि रेन्ज स्तर पर एक लॉगिन कर दीजिए जिसमें सबसे पहले जोन के तीनों रेन्ज आ जाये, और फिर वो अपना रेन्ज सेलेक्ट करें जैसे अभी के लिए देवीपाटन रेन्ज का बना दीजिए, उनके पास भी एक तो लॉगिन के बाद लाइव ड्यूटी ट्रैकर टैब जिसमें जो ड्यूटी का समरी विवरण व पूरी ड्यूटी देखने का फंक्शन जैसे एच0क्यू0 मास्टर में लगा है वो तथा दूसरा टैब अवकाश वाला पूरा , कि अपने रेन्ज के सभी जनपद के सभी थानों का एक साथ भी दिख जाये और जनपद सेलेक्ट करें, तो सिर्फ उसी जनपद का दिखे, ऐसे ही जोन और बाकी दोनों रेन्ज -बस्ती रेन्ज और गोरखपुर रेन्ज का भी कर दीजिए, जिसमें सुविधा सिर्फ उक्त दोनों टैब की ही रहेगी बस



### **Answer:27.07.2026 at 9.10AM**

रेंज लॉगिन और टैब्ड डैशबोर्ड आर्किटेक्चर डिज़ाइन किया।

रेंज लॉगिन और टैब्ड डैशबोर्ड आर्किटेक्चर डिज़ाइन किया।

समझ गया — यह दो हिस्सों का काम है: (A) रेंज-स्तर के लिए अलग, समर्पित लॉगिन-फ्लो (पहले परिक्षेत्र चुनें, फिर क्रेडेंशियल्स डालें), और (B) डैशबोर्ड को 2 टैब में बाँटना — "लाइव ड्यूटी ट्रैकर" (बिल्कुल HQ Tab1 जैसा) और "साप्ताहिक अवकाश"। चूँकि यह कोड जनपद-चयन के आधार पर पहले से district\_hq, range\_hq, zone\_hq तीनों के लिए एक जैसा काम करता है, यह अपने-आप बस्ती व गोरखपुर रेंज पर भी लागू हो जाएगा — अलग से कुछ नहीं करना पड़ेगा।



⚠️ यह बड़ा बदलाव है (पूरा हायरार्की-डैशबोर्ड सेक्शन दोबारा लिखा गया है), इसलिए कृपया लगाने से पहले अपनी फाइल का बैकअप ले लें।



भाग A — रेंज-स्तर का समर्पित लॉगिन

पैच A1 — auth\_helpers.py में नया फ़ंक्शन

फ़ाइल के अंत में जोड़ें:



python





def get\_range\_list():

&#x20;   """सभी परिक्षेत्रों (Ranges) की सूची — रेंज-स्तर लॉगिन स्क्रीन के ड्रॉपडाउन हेतु।"""

&#x20;   conn = \_get\_conn()

&#x20;   cursor = conn.cursor()

&#x20;   cursor.execute("SELECT range\_name FROM ranges ORDER BY range\_name")

&#x20;   result = \[r\[0] for r in cursor.fetchall()]

&#x20;   cursor.close()

&#x20;   conn.close()

&#x20;   return result

पैच A2 — app.py import अपडेट

ढूँढें:



python

from auth\_helpers import (

&#x20;   verify\_login, change\_user\_password, get\_district\_list,

&#x20;   get\_circle\_list, get\_thana\_list, get\_all\_thanas\_across\_districts,

&#x20;   get\_thanas\_for\_district\_hq, get\_thanas\_for\_range\_hq, get\_thanas\_for\_zone\_hq,

&#x20;   get\_districts\_for\_range, get\_districts\_for\_zone

)

इससे बदलें (अगर आपने पासवर्ड-रीसेट/वॉल्ट वाले पैच लगाए हैं, तो उन नामों को भी साथ रखें):



python

from auth\_helpers import (

&#x20;   verify\_login, change\_user\_password, get\_district\_list,

&#x20;   get\_circle\_list, get\_thana\_list, get\_all\_thanas\_across\_districts,

&#x20;   get\_thanas\_for\_district\_hq, get\_thanas\_for\_range\_hq, get\_thanas\_for\_zone\_hq,

&#x20;   get\_districts\_for\_range, get\_districts\_for\_zone, get\_range\_list

)

पैच A3 — session\_state में नया फ़्लैग

ढूँढें:



python

&#x20;   if "hierarchy\_direct\_login" not in st.session\_state:

&#x20;       st.session\_state.hierarchy\_direct\_login = False

इससे बदलें:



python

&#x20;   if "hierarchy\_direct\_login" not in st.session\_state:

&#x20;       st.session\_state.hierarchy\_direct\_login = False

&#x20;   if "range\_direct\_login" not in st.session\_state:

&#x20;       st.session\_state.range\_direct\_login = False

पैच A4 — नया लॉगिन-ब्लॉक जोड़ें

ऊपर की 2 लाइनें (मिलान हेतु):



python

&#x20;           if st.session\_state.hq\_direct\_login:

&#x20;               st.markdown("<h4 style='color:#002147; margin-top:0; text-align:center;'>🏛️ मुख्यालय (HQ) लॉगिन</h4>", unsafe\_allow\_html=True)

इसके ठीक पहले (यानी with st.container(border=True): के ठीक नीचे) यह नया ब्लॉक जोड़ें:



python

&#x20;           # =====================================================================

&#x20;           # ✅ नई सुविधा: परिक्षेत्र (Range) कार्यालय हेतु समर्पित लॉगिन —

&#x20;           # पहले जोन के सभी परिक्षेत्र दिखेंगे, फिर उसमें से अपना परिक्षेत्र चुनकर

&#x20;           # क्रेडेंशियल्स डालेंगे। थाना-लॉगिन जैसे ही, चयनित परिक्षेत्र व क्रेडेंशियल्स

&#x20;           # के असली परिक्षेत्र का मिलान अनिवार्य है।

&#x20;           # =====================================================================

&#x20;           if st.session\_state.range\_direct\_login:

&#x20;               st.markdown("<h4 style='color:#002147; margin-top:0; text-align:center;'>🧭 परिक्षेत्र (Range) कार्यालय लॉगिन</h4>", unsafe\_allow\_html=True)

&#x20;               if st.button("🔙 जनपद/सर्किल/थाना चयन पर वापस जाएं", use\_container\_width=True, key="range\_back\_btn"):

&#x20;                   st.session\_state.range\_direct\_login = False

&#x20;                   st.rerun()

&#x20;               st.markdown("<br>", unsafe\_allow\_html=True)



&#x20;               range\_options\_login = \["-- कृपया अपना परिक्षेत्र चुनें --"] + get\_range\_list()

&#x20;               selected\_range\_login = st.selectbox(

&#x20;                   "🎯 परिक्षेत्र चुनें", range\_options\_login, key="range\_login\_select"

&#x20;               )



&#x20;               if selected\_range\_login == "-- कृपया अपना परिक्षेत्र चुनें --":

&#x20;                   st.caption("ℹ️ कृपया आगे बढ़ने हेतु पहले अपना परिक्षेत्र चुनें।")

&#x20;               else:

&#x20;                   st.markdown(

&#x20;                       f"<p style='color:#1a7a1a; font-weight:bold; margin:6px 0;'>✅ चयनित परिक्षेत्र: {selected\_range\_login}</p>",

&#x20;                       unsafe\_allow\_html=True

&#x20;                   )

&#x20;                   username\_input = st.text\_input("👤 यूज़रनेम", placeholder="जैसे range\_devipatan", key="range\_login\_username")

&#x20;                   password\_input = st.text\_input("🔑 पासवर्ड", type="password", placeholder="••••••••", key="range\_login\_password")



&#x20;                   if st.button("🔓 सुरक्षा लॉगिन सत्यापित करें", use\_container\_width=True, key="range\_login\_btn"):

&#x20;                       u\_clean = username\_input.strip()

&#x20;                       p\_clean = password\_input.strip()

&#x20;                       user\_info = verify\_login(u\_clean, p\_clean)

&#x20;                       if user\_info is None or user\_info\["role"] != "range\_hq":

&#x20;                           st.error("❌ अमान्य यूज़रनेम अथवा पासवर्ड! कृपया सही विवरण दर्ज करें।")

&#x20;                       elif user\_info\["range\_name"] != selected\_range\_login:

&#x20;                           st.error(

&#x20;                               f"❌ अमान्य यूज़रनेम अथवा पासवर्ड! कृपया सही विवरण दर्ज करें। "

&#x20;                               f"(यह क्रेडेंशियल्स चयनित परिक्षेत्र \*\*{selected\_range\_login}\*\* से मेल नहीं खाते।)"

&#x20;                           )

&#x20;                       else:

&#x20;                           st.session\_state.logged\_in = True

&#x20;                           st.session\_state.user\_role = u\_clean

&#x20;                           st.session\_state.user\_id = user\_info\["user\_id"]

&#x20;                           st.session\_state.must\_change\_password = user\_info\["must\_change\_password"]

&#x20;                           st.session\_state.hierarchy\_role = "range\_hq"

&#x20;                           st.session\_state.hierarchy\_scope\_name = user\_info\["range\_name"]

&#x20;                           st.success("✅ क्रेडेंशियल्स सत्यापित! सुरक्षित सत्र प्रारंभ हो रहा है...")

&#x20;                           time.sleep(0.6)

&#x20;                           st.rerun()

पैच A5 — नया बटन जोड़ें

ढूँढें:



python

&#x20;               if st.button("🏢 जनपद HQ / परिक्षेत्र / जोन उपयोगकर्ता हैं? यहाँ क्लिक करें", use\_container\_width=True, key="hierarchy\_shortcut\_btn"):

&#x20;                   st.session\_state.hierarchy\_direct\_login = True

&#x20;                   st.rerun()

इससे बदलें:



python

&#x20;               if st.button("🏢 जनपद HQ / जोन उपयोगकर्ता हैं? यहाँ क्लिक करें", use\_container\_width=True, key="hierarchy\_shortcut\_btn"):

&#x20;                   st.session\_state.hierarchy\_direct\_login = True

&#x20;                   st.rerun()

&#x20;               if st.button("🧭 परिक्षेत्र (Range) कार्यालय उपयोगकर्ता हैं? यहाँ क्लिक करें", use\_container\_width=True, key="range\_shortcut\_btn"):

&#x20;                   st.session\_state.range\_direct\_login = True

&#x20;                   st.rerun()

नोट: पुराना "जनपद HQ / परिक्षेत्र / जोन" वाला संयुक्त लॉगिन अब सिर्फ़ "जनपद HQ / जोन" के लिए इस्तेमाल होगा (उसका underlying कोड role in ("district\_hq","range\_hq","zone\_hq") जांचता ही है, इसलिए पुराने रेंज-लॉगिन भी वहाँ से टूटेंगे नहीं — पर अब सही तरीक़ा नया समर्पित बटन है)।



भाग B — डैशबोर्ड को 2 टैब में बदलना

ऊपर की 2 लाइनें (मिलान हेतु, जस की तस मिलेंगी):



python

&#x20;   elif st.session\_state.get("hierarchy\_role") in ("district\_hq", "range\_hq", "zone\_hq"):

&#x20;       h\_role = st.session\_state.hierarchy\_role

नीचे पूरा पुराना हायरार्की-ब्लॉक (यह elif st.session\_state.get("hierarchy\_role")... से शुरू होकर, weekly-off वाले "❤️" ब्लॉक के अंत तक — यानी ठीक उस कमेंट लाइन तक जो कहती है # ✅ नई सुविधा: CIRCLE (सर्किल) USER VIEW) — पूरी तरह हटाकर, नीचे दिया नया ब्लॉक डालें:



python

&#x20;   elif st.session\_state.get("hierarchy\_role") in ("district\_hq", "range\_hq", "zone\_hq"):

&#x20;       h\_role = st.session\_state.hierarchy\_role

&#x20;       h\_scope\_name = st.session\_state.hierarchy\_scope\_name

&#x20;       h\_role\_label = {

&#x20;           "district\_hq": "🏢 जनपद HQ (व्यू-ओनली)",

&#x20;           "range\_hq": "🧭 परिक्षेत्र कार्यालय (व्यू-ओनली)",

&#x20;           "zone\_hq": "🌐 जोन कार्यालय (व्यू-ओनली)"

&#x20;       }\[h\_role]



&#x20;       st.markdown(f"<h2 style='color:#002147; margin-top:0;'>{h\_role\_label} — {h\_scope\_name}</h2>", unsafe\_allow\_html=True)

&#x20;       st.info("ℹ️ यह सिर्फ देखने (व्यू-ओनली) के लिए है — यहाँ से कोई ड्यूटी लगाई/बदली/डिलीट नहीं की जा सकती।")



&#x20;       if h\_role == "district\_hq":

&#x20;           scope\_thana\_list = get\_thanas\_for\_district\_hq(h\_scope\_name)

&#x20;       elif h\_role == "range\_hq":

&#x20;           scope\_thana\_list = get\_thanas\_for\_range\_hq(h\_scope\_name)

&#x20;       else:

&#x20;           scope\_thana\_list = get\_thanas\_for\_zone\_hq(h\_scope\_name)



&#x20;       if not scope\_thana\_list:

&#x20;           st.warning("⚠️ इस दायरे में अभी कोई थाना नहीं मिला।")

&#x20;       else:

&#x20;           scope\_thana\_list\_filtered = scope\_thana\_list

&#x20;           h\_view\_district = "सभी जनपद (इस दायरे के)"

&#x20;           if h\_role in ("range\_hq", "zone\_hq"):

&#x20;               if h\_role == "range\_hq":

&#x20;                   scope\_district\_list = get\_districts\_for\_range(h\_scope\_name)

&#x20;               else:

&#x20;                   scope\_district\_list = get\_districts\_for\_zone(h\_scope\_name)

&#x20;               h\_view\_district = st.selectbox(

&#x20;                   "🗺️ जनपद चुनें (चयन करने पर सिर्फ उसी जनपद का डेटा दिखेगा)",

&#x20;                   \["सभी जनपद (इस दायरे के)"] + scope\_district\_list,

&#x20;                   key="hierarchy\_view\_district"

&#x20;               )

&#x20;               if h\_view\_district != "सभी जनपद (इस दायरे के)":

&#x20;                   scope\_thana\_list\_filtered = get\_thanas\_for\_district\_hq(h\_view\_district)



&#x20;           if h\_role in ("range\_hq", "zone\_hq") and h\_view\_district != "सभी जनपद (इस दायरे के)":

&#x20;               st.markdown(f"""

&#x20;                   <div class="available-counter">

&#x20;                       🗺️ जनपद <span>{h\_view\_district}</span> में कुल थाने: <span>{len(scope\_thana\_list\_filtered)}</span>

&#x20;                   </div>

&#x20;               """, unsafe\_allow\_html=True)

&#x20;           else:

&#x20;               st.markdown(f"""

&#x20;                   <div class="available-counter">

&#x20;                       📊 इस दायरे में कुल थाने: <span>{len(scope\_thana\_list\_filtered)}</span>

&#x20;                   </div>

&#x20;               """, unsafe\_allow\_html=True)



&#x20;           h\_nav\_options = \[

&#x20;               ("h\_tab1", "📋 लाइव ड्यूटी ट्रैकर"),

&#x20;               ("h\_tab2", "🗓️ साप्ताहिक अवकाश"),

&#x20;           ]

&#x20;           h\_selected\_nav = render\_sidebar\_nav("hierarchy\_nav\_key", h\_nav\_options, title="📂 मेनू")



&#x20;           # =================================================================

&#x20;           # टैब 1: लाइव ड्यूटी ट्रैकर (HQ Tab1 जैसा — व्यू-ओनली, दायरे तक सीमित)

&#x20;           # =================================================================

&#x20;           if h\_selected\_nav == "h\_tab1":

&#x20;               h\_summary\_view\_date = st.date\_input("📅 सारांश हेतु दिनांक चुनें (डिफ़ॉल्ट: आज)", date.today(), key="h\_summary\_view\_date")



&#x20;               df\_h\_all = pd.DataFrame()

&#x20;               df\_h\_rem\_available = pd.DataFrame()

&#x20;               df\_h\_crosstab = None

&#x20;               df\_h\_remaining\_summary = pd.DataFrame(\[{'क्र0सं0': 1, 'कुल शेष कर्मी': 0}])

&#x20;               try:

&#x20;                   conn\_h\_summary = get\_db\_connection()

&#x20;                   if conn\_h\_summary is not None:

&#x20;                       cursor\_h\_summary = conn\_h\_summary.cursor()

&#x20;                       cursor\_h\_summary.execute("SET NAMES utf8mb4;")

&#x20;                       format\_strings\_hs = ','.join(\['%s'] \* len(scope\_thana\_list\_filtered))

&#x20;                       cursor\_h\_summary.execute("SELECT LOWER(TRIM(point\_name)) FROM thana\_duty\_points")

&#x20;                       h\_summary\_custom\_pts = set(\[r\[0] for r in cursor\_h\_summary.fetchall()])

&#x20;                       q\_h\_all = f"SELECT emp\_name, rank\_name, duty\_details, thana FROM duty\_allocations WHERE duty\_date = %s AND thana IN ({format\_strings\_hs})"

&#x20;                       df\_h\_all = pd.read\_sql(q\_h\_all, conn\_h\_summary, params=\[h\_summary\_view\_date] + scope\_thana\_list\_filtered)



&#x20;                       cursor\_h\_summary.execute(

&#x20;                           f"SELECT pno\_number, emp\_name, designation FROM employees WHERE Thana IN ({format\_strings\_hs})",

&#x20;                           scope\_thana\_list\_filtered

&#x20;                       )

&#x20;                       df\_h\_rem\_emp = pd.DataFrame(

&#x20;                           cursor\_h\_summary.fetchall(), columns=\['pno\_number', 'emp\_name', 'designation']

&#x20;                       )

&#x20;                       yesterday\_h\_rem = h\_summary\_view\_date - dt\_module.timedelta(days=1)

&#x20;                       cursor\_h\_summary.execute(f"""

&#x20;                           SELECT pno\_number, duty\_details, duty\_date FROM duty\_allocations

&#x20;                           WHERE thana IN ({format\_strings\_hs}) AND (

&#x20;                               duty\_date IN (%s, %s)

&#x20;                               OR (leave\_from IS NOT NULL AND leave\_to IS NOT NULL AND leave\_from <= %s AND leave\_to >= %s)

&#x20;                           )

&#x20;                       """, scope\_thana\_list\_filtered + \[h\_summary\_view\_date, yesterday\_h\_rem, h\_summary\_view\_date, h\_summary\_view\_date])

&#x20;                       import re as \_re\_h\_rem

&#x20;                       h\_busy\_pnos\_rem = set()

&#x20;                       for r\_pno\_hr, r\_details\_hr, r\_date\_hr in cursor\_h\_summary.fetchall():

&#x20;                           end\_dt\_hr = None

&#x20;                           full\_matches\_hr = \_re\_h\_rem.findall(r'(\\d{2}-\\d{2}-\\d{4})\\s+(\\d{1,2}:\\d{2})', r\_details\_hr or "")

&#x20;                           if full\_matches\_hr:

&#x20;                               last\_d\_hr, last\_t\_hr = full\_matches\_hr\[-1]

&#x20;                               try:

&#x20;                                   end\_dt\_hr = datetime.strptime(f"{last\_d\_hr} {last\_t\_hr}", "%d-%m-%Y %H:%M")

&#x20;                               except Exception:

&#x20;                                   end\_dt\_hr = None

&#x20;                           else:

&#x20;                               time\_only\_hr = \_re\_h\_rem.findall(r'(?<!\\d)(\\d{1,2}):(\\d{2})(?!\\d)', r\_details\_hr or "")

&#x20;                               r\_date\_only\_hr = r\_date\_hr.date() if isinstance(r\_date\_hr, datetime) else r\_date\_hr

&#x20;                               if time\_only\_hr and r\_date\_only\_hr:

&#x20;                                   last\_h\_hr, last\_m\_hr = time\_only\_hr\[-1]

&#x20;                                   try:

&#x20;                                       end\_dt\_hr = datetime.combine(r\_date\_only\_hr, dt\_module.time(int(last\_h\_hr), int(last\_m\_hr)))

&#x20;                                   except Exception:

&#x20;                                       end\_dt\_hr = None

&#x20;                           if end\_dt\_hr is not None and end\_dt\_hr < datetime.now():

&#x20;                               continue

&#x20;                           h\_busy\_pnos\_rem.add(norm\_pno(r\_pno\_hr))

&#x20;                       conn\_h\_summary.close()



&#x20;                       df\_h\_rem\_emp\['pno\_clean'] = df\_h\_rem\_emp\['pno\_number'].apply(norm\_pno)

&#x20;                       df\_h\_rem\_available = df\_h\_rem\_emp\[\~df\_h\_rem\_emp\['pno\_clean'].isin(h\_busy\_pnos\_rem)]

&#x20;                       if not df\_h\_rem\_available.empty:

&#x20;                           h\_rem\_row = {'क्र0सं0': 1}

&#x20;                           h\_rem\_row.update(df\_h\_rem\_available\['designation'].value\_counts().to\_dict())

&#x20;                           h\_rem\_row\['कुल शेष कर्मी'] = df\_h\_rem\_available.shape\[0]

&#x20;                           df\_h\_remaining\_summary = pd.DataFrame(\[h\_rem\_row])



&#x20;                       if not df\_h\_all.empty:

&#x20;                           h\_summary\_keywords = \["veer", "vinay", "chauraha", "वीर", "विनय", "चौराहा"]

&#x20;                           df\_h\_all\['श्रेणी'] = df\_h\_all\['duty\_details'].apply(

&#x20;                               lambda x: categorize\_duty\_detail(x, h\_summary\_custom\_pts, h\_summary\_keywords)

&#x20;                           )

&#x20;                           df\_h\_crosstab = pd.crosstab(

&#x20;                               df\_h\_all\['श्रेणी'], df\_h\_all\['rank\_name'],

&#x20;                               margins=True, margins\_name='कुल'

&#x20;                           )



&#x20;                       render\_colorful\_summary\_box(

&#x20;                           title\_left=f"दिनांक {h\_summary\_view\_date.strftime('%d-%m-%Y')} की ड्यूटी में लगे कर्मियों की समरी / विवरण",

&#x20;                           df\_left=df\_h\_crosstab,

&#x20;                           empty\_msg\_left="💡 इस दिनांक के लिए इस दायरे में अभी कोई ड्यूटी दर्ज नहीं हुई है।",

&#x20;                           title\_right=f"शेष बचे कर्मियों का विवरण दिनांक {h\_summary\_view\_date.strftime('%d-%m-%Y')}",

&#x20;                           df\_right=df\_h\_remaining\_summary

&#x20;                       )

&#x20;               except Exception:

&#x20;                   pass



&#x20;               st.markdown("#### 🔍 पदवार कर्मी-नाम विवरण")

&#x20;               h\_drill\_col1, h\_drill\_col2 = st.columns(2)

&#x20;               with h\_drill\_col1:

&#x20;                   st.markdown("\*\*🔵 ड्यूटी में लगे कर्मी — पद चुनें\*\*")

&#x20;                   h\_busy\_ranks = sorted(df\_h\_all\['rank\_name'].unique().tolist()) if not df\_h\_all.empty else \[]

&#x20;                   if h\_busy\_ranks:

&#x20;                       h\_selected\_busy\_rank = st.selectbox(

&#x20;                           "पद", \["-- पद चुनें --"] + h\_busy\_ranks, key="h\_summary\_busy\_rank\_select"

&#x20;                       )

&#x20;                       if h\_selected\_busy\_rank != "-- पद चुनें --":

&#x20;                           df\_names\_busy\_h = df\_h\_all\[df\_h\_all\['rank\_name'] == h\_selected\_busy\_rank]\[\['emp\_name', 'thana']]

&#x20;                           df\_names\_busy\_h.columns = \['नाम', 'थाना']

&#x20;                           st.success(f"✅ कुल {len(df\_names\_busy\_h)} कर्मी:")

&#x20;                           st.dataframe(df\_names\_busy\_h, hide\_index=True, use\_container\_width=True)

&#x20;                   else:

&#x20;                       st.caption("इस दिनांक को कोई ड्यूटी दर्ज नहीं है।")

&#x20;               with h\_drill\_col2:

&#x20;                   st.markdown("\*\*🟢 शेष/उपलब्ध कर्मी — पद चुनें\*\*")

&#x20;                   h\_avail\_ranks = sorted(df\_h\_rem\_available\['designation'].unique().tolist()) if not df\_h\_rem\_available.empty else \[]

&#x20;                   if h\_avail\_ranks:

&#x20;                       h\_selected\_avail\_rank = st.selectbox(

&#x20;                           "पद", \["-- पद चुनें --"] + h\_avail\_ranks, key="h\_summary\_avail\_rank\_select"

&#x20;                       )

&#x20;                       if h\_selected\_avail\_rank != "-- पद चुनें --":

&#x20;                           df\_avail\_display\_h = df\_h\_rem\_available\[

&#x20;                               df\_h\_rem\_available\['designation'] == h\_selected\_avail\_rank

&#x20;                           ]\[\['emp\_name', 'pno\_clean']].reset\_index(drop=True)

&#x20;                           df\_avail\_display\_h.columns = \['नाम', 'PNO']

&#x20;                           df\_avail\_display\_h.insert(0, 'क्रम सं.', range(1, len(df\_avail\_display\_h) + 1))

&#x20;                           st.success(f"✅ कुल {len(df\_avail\_display\_h)} कर्मी:")

&#x20;                           st.dataframe(df\_avail\_display\_h, hide\_index=True, use\_container\_width=True)

&#x20;                   else:

&#x20;                       st.caption("इस दिनांक को कोई कर्मी शेष नहीं है।")



&#x20;               try:

&#x20;                   import io as \_io\_h\_summary

&#x20;                   h\_summary\_excel\_buf = \_io\_h\_summary.BytesIO()

&#x20;                   with pd.ExcelWriter(h\_summary\_excel\_buf, engine='openpyxl') as writer:

&#x20;                       if df\_h\_crosstab is not None:

&#x20;                           df\_h\_crosstab.to\_excel(writer, sheet\_name='ड्यूटी में लगे (पदवार)')

&#x20;                       df\_h\_remaining\_summary.to\_excel(writer, sheet\_name='शेष उपलब्ध (पदवार)', index=False)

&#x20;                   h\_summary\_excel\_buf.seek(0)

&#x20;                   st.download\_button(

&#x20;                       label="⬇️ समरी Excel में डाउनलोड करें",

&#x20;                       data=h\_summary\_excel\_buf,

&#x20;                       file\_name=f"duty\_summary\_{h\_scope\_name}\_{h\_summary\_view\_date.strftime('%Y%m%d')}.xlsx",

&#x20;                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",

&#x20;                       use\_container\_width=True,

&#x20;                       key="h\_summary\_download\_btn"

&#x20;                   )

&#x20;               except Exception:

&#x20;                   pass



&#x20;               st.markdown("---")

&#x20;               st.markdown("#### 🔍 दैनिक विंग फ़िल्टर एवं लाइव ऑडिट टूल्स")

&#x20;               h\_c1, h\_c2 = st.columns(2)

&#x20;               with h\_c1:

&#x20;                   h\_target\_track\_date = st.date\_input("ऑडिट दिनांक", date.today(), key="h\_track\_date\_v1")

&#x20;               with h\_c2:

&#x20;                   h\_target\_track\_thana = st.selectbox("थाना फ़िल्टर", \["चयनित दायरे के सभी थाने"] + scope\_thana\_list\_filtered, key="h\_track\_thana\_v1")



&#x20;               if st.button("🔍 लाइव डेटाबेस सिंक एवं रीफ्रेश करें", type="primary", use\_container\_width=True, key="h\_live\_refresh\_btn"):

&#x20;                   conn\_h = get\_db\_connection()

&#x20;                   if conn\_h is not None:

&#x20;                       try:

&#x20;                           cursor\_h = conn\_h.cursor()

&#x20;                           cursor\_h.execute("SET NAMES utf8mb4;")

&#x20;                           target\_thana\_filter\_h = (

&#x20;                               scope\_thana\_list\_filtered if h\_target\_track\_thana == "चयनित दायरे के सभी थाने" else \[h\_target\_track\_thana]

&#x20;                           )

&#x20;                           format\_strings\_hl = ','.join(\['%s'] \* len(target\_thana\_filter\_h))



&#x20;                           q\_alloc\_h = f"""

&#x20;                               SELECT duty\_date AS 'दिनांक', pno\_number AS 'PNO नंबर',

&#x20;                                      emp\_name AS 'कर्मचारी का नाम', rank\_name AS 'पदनाम',

&#x20;                                      thana AS 'थाना/शाखा', duty\_details AS 'आवंटित ड्यूटी विवरण'

&#x20;                               FROM duty\_allocations WHERE duty\_date = %s AND thana IN ({format\_strings\_hl})

&#x20;                           """

&#x20;                           df\_live\_duty\_h = pd.read\_sql(q\_alloc\_h, conn\_h, params=\[h\_target\_track\_date] + target\_thana\_filter\_h)

&#x20;                           if 'PNO नंबर' in df\_live\_duty\_h.columns:

&#x20;                               df\_live\_duty\_h\['PNO नंबर'] = df\_live\_duty\_h\['PNO नंबर'].apply(norm\_pno)



&#x20;                           thana\_custom\_sets\_h = set()

&#x20;                           try:

&#x20;                               cursor\_chk\_h = conn\_h.cursor()

&#x20;                               cursor\_chk\_h.execute("SELECT LOWER(TRIM(point\_name)) FROM thana\_duty\_points")

&#x20;                               thana\_custom\_sets\_h = set(\[row\[0] for row in cursor\_chk\_h.fetchall()])

&#x20;                               cursor\_chk\_h.close()

&#x20;                           except Exception:

&#x20;                               pass



&#x20;                           common\_keywords\_h = \["veer", "vinay", "chauraha", "वीर", "विनय", "चौराहा"]

&#x20;                           formatted\_date\_str\_h = h\_target\_track\_date.strftime('%d-%m-%Y')

&#x20;                           display\_scope\_name\_h = "चयनित दायरे के समस्त थानों का संयुक्त" if h\_target\_track\_thana == "चयनित दायरे के सभी थाने" else f" {h\_target\_track\_thana}"



&#x20;                           if df\_live\_duty\_h.empty:

&#x20;                               st.info("💡 चयनित फ़िल्टर और तिथि के अनुसार कोई ड्यूटी नहीं मिली।")

&#x20;                           else:

&#x20;                               df\_live\_duty\_h\['\_\_श्रेणी\_\_'] = df\_live\_duty\_h\['आवंटित ड्यूटी विवरण'].apply(

&#x20;                                   lambda x: categorize\_duty\_detail(x, thana\_custom\_sets\_h, common\_keywords\_h)

&#x20;                               )

&#x20;                               df\_manual\_h = df\_live\_duty\_h\[df\_live\_duty\_h\['\_\_श्रेणी\_\_'] == 'मैनुअल ड्यूटी'].drop(columns='\_\_श्रेणी\_\_')

&#x20;                               df\_auto\_h = df\_live\_duty\_h\[df\_live\_duty\_h\['\_\_श्रेणी\_\_'] == 'ऑटो-ड्यूटी'].drop(columns='\_\_श्रेणी\_\_')

&#x20;                               df\_leave\_h = df\_live\_duty\_h\[df\_live\_duty\_h\['\_\_श्रेणी\_\_'] == 'अवकाश'].drop(columns='\_\_श्रेणी\_\_')

&#x20;                               df\_special\_h = df\_live\_duty\_h\[df\_live\_duty\_h\['\_\_श्रेणी\_\_'] == 'विशेष ड्यूटी'].drop(columns='\_\_श्रेणी\_\_')



&#x20;                               count\_manual\_h, count\_auto\_h, count\_leave\_h, count\_special\_h = len(df\_manual\_h), len(df\_auto\_h), len(df\_leave\_h), len(df\_special\_h)



&#x20;                               st.success(

&#x20;                                   f"📊 \*\*कुल ड्यूटी रिकॉर्ड ({formatted\_date\_str\_h}):\*\* "

&#x20;                                   f"मैनुअल: \*\*{count\_manual\_h}\*\* | ऑटो: \*\*{count\_auto\_h}\*\* | "

&#x20;                                   f"अवकाश: \*\*{count\_leave\_h}\*\* | विशेष ड्यूटी: \*\*{count\_special\_h}\*\*"

&#x20;                               )

&#x20;                               st.markdown("---")



&#x20;                               df\_h\_remaining\_staff = pd.DataFrame()

&#x20;                               conn\_h\_remaining\_pre = get\_db\_connection()

&#x20;                               if conn\_h\_remaining\_pre is not None:

&#x20;                                   try:

&#x20;                                       cursor\_h\_remaining\_pre = conn\_h\_remaining\_pre.cursor()

&#x20;                                       cursor\_h\_remaining\_pre.execute("SET NAMES utf8mb4;")

&#x20;                                       q\_emp\_hl = f"SELECT pno\_number, emp\_name, designation, Thana, mobile\_number FROM employees WHERE Thana IN ({format\_strings\_hl}) ORDER BY Thana, designation, emp\_name ASC"

&#x20;                                       cursor\_h\_remaining\_pre.execute(q\_emp\_hl, target\_thana\_filter\_h)

&#x20;                                       df\_h\_remaining\_all\_emp = pd.DataFrame(

&#x20;                                           cursor\_h\_remaining\_pre.fetchall(),

&#x20;                                           columns=\['pno\_number', 'emp\_name', 'designation', 'Thana', 'mobile\_number']

&#x20;                                       )

&#x20;                                       yesterday\_h\_remaining\_pre = h\_target\_track\_date - dt\_module.timedelta(days=1)

&#x20;                                       q\_busy\_hl = f"""

&#x20;                                           SELECT pno\_number, duty\_details, duty\_date FROM duty\_allocations

&#x20;                                           WHERE thana IN ({format\_strings\_hl}) AND (

&#x20;                                               duty\_date IN (%s, %s)

&#x20;                                               OR (leave\_from IS NOT NULL AND leave\_to IS NOT NULL AND leave\_from <= %s AND leave\_to >= %s)

&#x20;                                           )

&#x20;                                       """

&#x20;                                       cursor\_h\_remaining\_pre.execute(

&#x20;                                           q\_busy\_hl,

&#x20;                                           target\_thana\_filter\_h + \[h\_target\_track\_date, yesterday\_h\_remaining\_pre, h\_target\_track\_date, h\_target\_track\_date]

&#x20;                                       )

&#x20;                                       import re as \_re\_h\_remaining\_pre

&#x20;                                       h\_remaining\_busy\_pnos\_pre = set()

&#x20;                                       for r\_pno\_hrp, r\_details\_hrp, r\_date\_hrp in cursor\_h\_remaining\_pre.fetchall():

&#x20;                                           end\_dt\_hrp = None

&#x20;                                           full\_dt\_matches\_hrp = \_re\_h\_remaining\_pre.findall(

&#x20;                                               r'(\\d{2}-\\d{2}-\\d{4})\\s+(\\d{1,2}:\\d{2})', r\_details\_hrp or ""

&#x20;                                           )

&#x20;                                           if full\_dt\_matches\_hrp:

&#x20;                                               last\_date\_hrp, last\_time\_hrp = full\_dt\_matches\_hrp\[-1]

&#x20;                                               try:

&#x20;                                                   end\_dt\_hrp = datetime.strptime(f"{last\_date\_hrp} {last\_time\_hrp}", "%d-%m-%Y %H:%M")

&#x20;                                               except Exception:

&#x20;                                                   end\_dt\_hrp = None

&#x20;                                           else:

&#x20;                                               time\_only\_matches\_hrp = \_re\_h\_remaining\_pre.findall(

&#x20;                                                   r'(?<!\\d)(\\d{1,2}):(\\d{2})(?!\\d)', r\_details\_hrp or ""

&#x20;                                               )

&#x20;                                               r\_date\_only\_hrp = r\_date\_hrp.date() if isinstance(r\_date\_hrp, datetime) else r\_date\_hrp

&#x20;                                               if time\_only\_matches\_hrp and r\_date\_only\_hrp:

&#x20;                                                   last\_h\_hrp, last\_m\_hrp = time\_only\_matches\_hrp\[-1]

&#x20;                                                   try:

&#x20;                                                       end\_dt\_hrp = datetime.combine(r\_date\_only\_hrp, dt\_module.time(int(last\_h\_hrp), int(last\_m\_hrp)))

&#x20;                                                   except Exception:

&#x20;                                                       end\_dt\_hrp = None

&#x20;                                           if end\_dt\_hrp is not None and end\_dt\_hrp < datetime.now():

&#x20;                                               continue

&#x20;                                           h\_remaining\_busy\_pnos\_pre.add(norm\_pno(r\_pno\_hrp))

&#x20;                                       cursor\_h\_remaining\_pre.close()

&#x20;                                       conn\_h\_remaining\_pre.close()



&#x20;                                       df\_h\_remaining\_all\_emp\['pno\_clean'] = df\_h\_remaining\_all\_emp\['pno\_number'].apply(norm\_pno)

&#x20;                                       df\_h\_remaining\_staff = df\_h\_remaining\_all\_emp\[

&#x20;                                           \~df\_h\_remaining\_all\_emp\['pno\_clean'].isin(h\_remaining\_busy\_pnos\_pre)

&#x20;                                       ].copy()

&#x20;                                   except Exception:

&#x20;                                       if conn\_h\_remaining\_pre.is\_connected():

&#x20;                                           conn\_h\_remaining\_pre.close()



&#x20;                               h\_live\_sub1, h\_live\_sub2, h\_live\_sub3, h\_live\_sub4, h\_live\_sub5, h\_live\_sub6 = st.tabs(\[

&#x20;                                   f"🏢 मैनुअल ({count\_manual\_h})",

&#x20;                                   f"🤖 ऑटो-ड्यूटी ({count\_auto\_h})",

&#x20;                                   f"🏖️ अवकाश ({count\_leave\_h})",

&#x20;                                   f"⭐ विशेष ड्यूटी ({count\_special\_h})",

&#x20;                                   f"📊 संयुक्त सूची ({len(df\_live\_duty\_h)})",

&#x20;                                   f"🟢 शेष/उपलब्ध ({len(df\_h\_remaining\_staff)})"

&#x20;                               ])



&#x20;                               with h\_live\_sub1:

&#x20;                                   if count\_manual\_h > 0:

&#x20;                                       df\_mh = df\_manual\_h.sort\_values(by='आवंटित ड्यूटी विवरण', kind='stable').reset\_index(drop=True)

&#x20;                                       df\_mh.insert(0, 'क्रम सं.', range(1, len(df\_mh) + 1))

&#x20;                                       st.dataframe(df\_mh, use\_container\_width=True, hide\_index=True)

&#x20;                                   else:

&#x20;                                       st.info("📌 कोई मैनुअल ड्यूटी रिकॉर्ड नहीं मिला।")

&#x20;                               with h\_live\_sub2:

&#x20;                                   if count\_auto\_h > 0:

&#x20;                                       df\_ah = df\_auto\_h.sort\_values(by='आवंटित ड्यूटी विवरण', kind='stable').reset\_index(drop=True)

&#x20;                                       df\_ah.insert(0, 'क्रम सं.', range(1, len(df\_ah) + 1))

&#x20;                                       st.dataframe(df\_ah, use\_container\_width=True, hide\_index=True)

&#x20;                                   else:

&#x20;                                       st.info("📌 कोई ऑटो-ड्यूटी रिकॉर्ड नहीं मिला।")

&#x20;                               with h\_live\_sub3:

&#x20;                                   if count\_leave\_h > 0:

&#x20;                                       df\_lh = df\_leave\_h.sort\_values(by='कर्मचारी का नाम', kind='stable').reset\_index(drop=True)

&#x20;                                       df\_lh.insert(0, 'क्रम सं.', range(1, len(df\_lh) + 1))

&#x20;                                       st.dataframe(df\_lh, use\_container\_width=True, hide\_index=True)

&#x20;                                   else:

&#x20;                                       st.info("📌 इस तिथि को कोई कर्मी अवकाश पर नहीं है।")

&#x20;                               with h\_live\_sub4:

&#x20;                                   if count\_special\_h > 0:

&#x20;                                       df\_sh = df\_special\_h.sort\_values(by='कर्मचारी का नाम', kind='stable').reset\_index(drop=True)

&#x20;                                       df\_sh.insert(0, 'क्रम सं.', range(1, len(df\_sh) + 1))

&#x20;                                       st.dataframe(df\_sh, use\_container\_width=True, hide\_index=True)

&#x20;                                   else:

&#x20;                                       st.info("📌 इस तिथि को कोई विशेष ड्यूटी दर्ज नहीं है।")

&#x20;                               with h\_live\_sub5:

&#x20;                                   df\_combined\_h = df\_live\_duty\_h.rename(columns={'\_\_श्रेणी\_\_': 'श्रेणी'})

&#x20;                                   cols\_order\_h = \['श्रेणी'] + \[c for c in df\_combined\_h.columns if c != 'श्रेणी']

&#x20;                                   df\_combined\_h = df\_combined\_h\[cols\_order\_h].sort\_values(

&#x20;                                       by=\['श्रेणी', 'आवंटित ड्यूटी विवरण'], kind='stable'

&#x20;                                   ).reset\_index(drop=True)

&#x20;                                   df\_combined\_h.insert(0, 'क्रम सं.', range(1, len(df\_combined\_h) + 1))

&#x20;                                   st.dataframe(df\_combined\_h, use\_container\_width=True, hide\_index=True)

&#x20;                               with h\_live\_sub6:

&#x20;                                   st.markdown(f"### 🟢 शेष / उपलब्ध कर्मी सूची — {display\_scope\_name\_h}, दिनांक: {formatted\_date\_str\_h} (कुल: {len(df\_h\_remaining\_staff)})")

&#x20;                                   if not df\_h\_remaining\_staff.empty:

&#x20;                                       df\_h\_remaining\_display = pd.DataFrame({

&#x20;                                           "नाम": df\_h\_remaining\_staff\['emp\_name'],

&#x20;                                           "पदनाम": df\_h\_remaining\_staff\['designation'],

&#x20;                                           "थाना": df\_h\_remaining\_staff\['Thana'],

&#x20;                                           "PNO": df\_h\_remaining\_staff\['pno\_clean'],

&#x20;                                           "मोबाइल नंबर": df\_h\_remaining\_staff\['mobile\_number'].fillna("N/A")

&#x20;                                       }).sort\_values(by=\['थाना', 'पदनाम', 'नाम'], kind='stable').reset\_index(drop=True)

&#x20;                                       df\_h\_remaining\_display.insert(0, 'क्रम सं.', range(1, len(df\_h\_remaining\_display) + 1))

&#x20;                                       st.success(f"✅ इस समय {len(df\_h\_remaining\_staff)} कर्मी किसी भी ड्यूटी/अवकाश में नहीं हैं — उपलब्ध हैं।")

&#x20;                                       st.dataframe(df\_h\_remaining\_display, use\_container\_width=True, hide\_index=True)

&#x20;                                   else:

&#x20;                                       st.info("ℹ️ इस समय चयनित फ़िल्टर के अनुसार सभी कर्मियों की ड्यूटी/अवकाश लग चुकी है — कोई कर्मी शेष नहीं है।")

&#x20;                       except Exception as e\_main\_h:

&#x20;                           st.error(f"डेटाबेस सिंक त्रुटि: {str(e\_main\_h)}")

&#x20;                       finally:

&#x20;                           conn\_h.close()



&#x20;           # =================================================================

&#x20;           # टैब 2: साप्ताहिक अवकाश (HQ Tab7 जैसा — दायरे तक सीमित, हरे रंग हाइलाइट सहित)

&#x20;           # =================================================================

&#x20;           elif h\_selected\_nav == "h\_tab2":

&#x20;               st.markdown(f"### 🗓️ {h\_scope\_name} - साप्ताहिक अवकाश (व्यू-ओनली)")

&#x20;               st.caption(

&#x20;                   "ℹ️ जब भी किसी कर्मी की मैनुअल/ऑटो/विशेष ड्यूटी लगती है (अवकाश/गैर हाजिर/निलम्बित को छोड़कर), "

&#x20;                   "उसकी ड्यूटी-तिथि से अगले 7वें दिन को यहाँ साप्ताहिक अवकाश के रूप में दिखाया जाता है।"

&#x20;               )

&#x20;               h\_wo\_view\_date = st.date\_input("📅 दिनांक चुनें (डिफ़ॉल्ट: आज)", date.today(), key="h\_wo\_view\_date\_tab")



&#x20;               conn\_h\_wo = get\_db\_connection()

&#x20;               if conn\_h\_wo is not None:

&#x20;                   try:

&#x20;                       format\_strings\_h\_wo = ','.join(\['%s'] \* len(scope\_thana\_list\_filtered))

&#x20;                       q\_h\_wo = f"""

&#x20;                           SELECT thana\_name, emp\_name, pno\_number, mobile\_number, rank\_name, duty\_point, weekly\_off\_date

&#x20;                           FROM weekly\_off\_tracking

&#x20;                           WHERE thana\_name IN ({format\_strings\_h\_wo}) AND weekly\_off\_date = %s

&#x20;                           ORDER BY thana\_name, emp\_name

&#x20;                       """

&#x20;                       df\_h\_wo = pd.read\_sql(q\_h\_wo, conn\_h\_wo, params=scope\_thana\_list\_filtered + \[h\_wo\_view\_date])

&#x20;                       conn\_h\_wo.close()



&#x20;                       if not df\_h\_wo.empty:

&#x20;                           df\_h\_wo\_display = pd.DataFrame({

&#x20;                               "थाना": df\_h\_wo\['thana\_name'],

&#x20;                               "कर्मी का नाम": df\_h\_wo\['emp\_name'],

&#x20;                               "पदनाम": df\_h\_wo\['rank\_name'],

&#x20;                               "PNO": df\_h\_wo\['pno\_number'].apply(norm\_pno),

&#x20;                               "मोबाइल नंबर": df\_h\_wo\['mobile\_number'].fillna("N/A"),

&#x20;                               "ड्यूटी प्वाइंट": df\_h\_wo\['duty\_point'].apply(strip\_duty\_datetime\_range),

&#x20;                               "साप्ताहिक अवकाश दिनांक": df\_h\_wo\['weekly\_off\_date'].apply(lambda d: d.strftime('%d-%m-%Y'))

&#x20;                           })

&#x20;                           df\_h\_wo\_display.insert(0, 'क्रम सं.', range(1, len(df\_h\_wo\_display) + 1))

&#x20;                           def \_highlight\_h\_wo\_date\_col(df\_wo\_style):

&#x20;                               styles = pd.DataFrame('', index=df\_wo\_style.index, columns=df\_wo\_style.columns)

&#x20;                               if 'साप्ताहिक अवकाश दिनांक' in df\_wo\_style.columns:

&#x20;                                   styles\['साप्ताहिक अवकाश दिनांक'] = 'background-color:#A5D6A7; font-weight:bold; color:#1B5E20;'

&#x20;                               return styles

&#x20;                           styled\_h\_wo = df\_h\_wo\_display.style.apply(\_highlight\_h\_wo\_date\_col, axis=None)

&#x20;                           try:

&#x20;                               styled\_h\_wo = styled\_h\_wo.hide(axis="index")

&#x20;                           except Exception:

&#x20;                               try:

&#x20;                                   styled\_h\_wo = styled\_h\_wo.hide\_index()

&#x20;                               except Exception:

&#x20;                                   pass

&#x20;                           st.success(f"✅ कुल {len(df\_h\_wo\_display)} कर्मी।")

&#x20;                           st.dataframe(styled\_h\_wo, use\_container\_width=True)

&#x20;                       else:

&#x20;                           st.info("ℹ️ इस दिनांक को चयनित दायरे में साप्ताहिक अवकाश निर्धारित नहीं है।")

&#x20;                   except Exception as e\_h\_wo:

&#x20;                       st.error(f"साप्ताहिक अवकाश लोड त्रुटि: {e\_h\_wo}")

&#x20;                       if conn\_h\_wo.is\_connected():

&#x20;                           conn\_h\_wo.close()

नीचे की 2 लाइनें (जस की तस मिलेंगी — ठीक इसके बाद आती है):



python

&#x20;   # =========================================================================

&#x20;   # ✅ नई सुविधा: CIRCLE (सर्किल) USER VIEW — सिर्फ अपने सर्किल के थानों का

नतीजा

नया समर्पित बटन "🧭 परिक्षेत्र (Range) कार्यालय उपयोगकर्ता हैं?" — पहले परिक्षेत्र-ड्रॉपडाउन (जोन के सभी परिक्षेत्र), फिर यूज़रनेम/पासवर्ड — बिल्कुल थाना-लॉगिन जैसा क्रॉस-चेक।

लॉगिन के बाद साइडबार में 2 टैब: "📋 लाइव ड्यूटी ट्रैकर" (HQ Tab1 जैसा — कलरफुल समरी, पदवार नाम-सूची, Excel डाउनलोड, मैनुअल/ऑटो/अवकाश/विशेष/संयुक्त/शेष 6 उप-टैब) और "🗓️ साप्ताहिक अवकाश" (हरे रंग हाइलाइट सहित)।

ऊपर एक "जनपद चुनें" ड्रॉपडाउन — "सभी जनपद" चुनने पर पूरे परिक्षेत्र का संयुक्त डेटा, किसी एक जनपद चुनने पर सिर्फ़ उसी का डेटा — दोनों टैब पर लागू।

चूँकि यह hierarchy\_role (district\_hq/range\_hq/zone\_hq तीनों) पर एक जैसा काम करता है, बस्ती रेंज व गोरखपुर रेंज के लिए अलग से कुछ नहीं करना — बस उनके लिए भी 09\_create\_range\_zone\_logins.py जैसे लॉगिन DB में बना दें, बाकी सब अपने-आप काम करेगा।

