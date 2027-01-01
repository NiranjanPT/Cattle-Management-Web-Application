"""Interface text in English and Marathi.

English is written directly in the templates and in app.py, wrapped as _('...') or tr("...").
MR maps each English text to Marathi; anything missing is shown in English. Text with
{placeholders} is filled in after translation, so a translation can move them around.
Data stored in English in the database (animal types, statuses, vaccines...) is translated
for display only. tests/test_i18n.py checks that every text has a Marathi entry.
Text people type themselves (animal names, notes, products...) is machine-translated instead:
see machine_translate below and data_text in app.py.
"""
import html
import re
from concurrent.futures import ThreadPoolExecutor, wait

from deep_translator import MyMemoryTranslator

LANGS = {"en": "English", "mr": "मराठी"}

BRAND = "VrushaA2 Dairy Tech"
COMPANY = "VrushaA2 Dairy Tech Pvt. Ltd."
TAGLINE = "From sanskar to prosperity"

MR = {
    # ---------------------------------------------------------------- brand and website
    BRAND: "वृषाA2 डेरीटेक",
    COMPANY: "वृषाA2 डेरीटेक प्रा. लि.",
    TAGLINE: "संस्कारातून समृद्धीकडे",
    "Sangli": "सांगली",
    "Home": "मुख्यपृष्ठ",
    "Website": "वेबसाइट",
    "Our website": "आमची वेबसाइट",
    "Language": "भाषा",
    "About us": "आमच्याविषयी",
    "Products": "उत्पादने",
    "Contact": "संपर्क",
    "Pure A2 milk from desi cows": "देशी गायींचे शुद्ध A2 दूध",
    "Pure A2 milk, ghee and dairy products from desi cows that we raise with care, the traditional way.":
        "आम्ही प्रेमाने आणि पारंपरिक पद्धतीने सांभाळलेल्या देशी गायींचे शुद्ध A2 दूध, तूप आणि दुग्धजन्य पदार्थ.",
    "Order fresh dairy": "ताजे दुग्धपदार्थ मागवा",
    "See our products": "आमची उत्पादने पाहा",
    "desi cattle in our care": "देशी गोवंश आमच्या देखभालीत",
    "dairy products": "दुग्धजन्य उत्पादने",
    "milk from indigenous breeds": "देशी जातींचे दूध",
    "Our values": "आमची मूल्ये",
    "VrushaA2 Dairy Tech brings the goodness of the Indian desi cow to your home. Our work rests on sanskar: "
    "caring for every animal, honest food and respect for tradition.":
        "वृषाA2 डेरीटेक भारतीय देशी गायीचे सत्त्व तुमच्या घरापर्यंत पोहोचवते. आमचे काम संस्कारांवर उभे आहे: "
        "प्रत्येक जनावराची काळजी, प्रामाणिक अन्न आणि परंपरेचा आदर.",
    "Desi cows": "देशी गायी",
    "Indigenous Indian breeds such as Gir and Khillar, known for their A2 milk.":
        "गीर, खिल्लार यांसारख्या भारतीय देशी जाती, ज्या A2 दुधासाठी ओळखल्या जातात.",
    "Natural feed and care": "नैसर्गिक चारा आणि निगा",
    "Green fodder, clean water and regular check-ups and vaccinations, recorded for every animal.":
        "हिरवा चारा, स्वच्छ पाणी आणि नियमित तपासणी व लसीकरण, प्रत्येक जनावराची नोंद ठेवून.",
    "Fresh and clean": "ताजे आणि स्वच्छ",
    "Milked every morning and evening, handled hygienically and delivered fresh.":
        "दररोज सकाळ-संध्याकाळ दोहन, स्वच्छतेने हाताळणी आणि ताजे वितरण.",
    "Rooted in tradition": "परंपरेशी नाळ",
    "We follow the Hindu calendar for gau seva and havan. From sanskar to prosperity.":
        "गोसेवा आणि हवनासाठी आम्ही हिंदू पंचांग पाळतो. संस्कारातून समृद्धीकडे.",
    "Our products": "आमची उत्पादने",
    "Order": "ऑर्डर",
    "Out of stock": "साठा संपला",
    "Our product list is coming soon.": "आमची उत्पादन यादी लवकरच येत आहे.",
    "Today's panchang": "आजचे पंचांग",
    "Calculated for sunrise at {place}. Customers can see the full Hindu calendar after logging in.":
        "{place} येथील सूर्योदयानुसार. ग्राहकांना लॉग इन केल्यावर संपूर्ण हिंदू पंचांग पाहता येते.",
    "Create an account": "खाते तयार करा",
    "Staff and customer login": "कर्मचारी व ग्राहक लॉग इन",

    # ---------------------------------------------------------------- menu, login, account
    "Dashboard": "डॅशबोर्ड",
    "Cattle": "जनावरे",
    "Records": "नोंदी",
    "Health": "आरोग्य",
    "Vaccinations": "लसीकरण",
    "Feeding": "चारा",
    "Breeding": "प्रजनन",
    "Milk production": "दूध उत्पादन",
    "Shop": "दुकान",
    "Storefront": "ग्राहक दुकान",
    "Products and stock": "उत्पादने आणि साठा",
    "Customer orders": "ग्राहकांच्या ऑर्डर",
    "New orders: {n}": "नवीन ऑर्डर: {n}",
    "Expected delivery": "अपेक्षित पोहोच तारीख",
    "Delivery unavailable": "घरपोच सेवा उपलब्ध नाही",
    "Order #{id} confirmed: delivery unavailable.": "ऑर्डर #{id} निश्चित: घरपोच सेवा उपलब्ध नाही.",
    "Please enter the expected delivery date to confirm this order.":
        "ही ऑर्डर निश्चित करण्यासाठी अपेक्षित पोहोच तारीख भरा.",
    "The expected delivery date cannot be in the past.": "अपेक्षित पोहोच तारीख मागील असू शकत नाही.",
    "Order #{id} confirmed: expected delivery {date}.": "ऑर्डर #{id} निश्चित: अपेक्षित पोहोच {date}.",
    "Tasks": "कामे",
    "Calendar": "पंचांग",
    "Users": "वापरकर्ते",
    "My orders": "माझ्या ऑर्डर",
    "Log in": "लॉग इन",
    "Log out": "बाहेर पडा",
    "Username": "वापरकर्ता नाव",
    "Password": "पासवर्ड",
    "New customer?": "नवीन ग्राहक?",
    "to order dairy products.": "आणि दुग्धजन्य पदार्थ मागवा.",
    "Back to the website": "वेबसाइटवर परत",
    "Back to home": "मुख्यपृष्ठावर परत जा",
    "Create account": "खाते तयार करा",
    "Create a customer account": "ग्राहक खाते तयार करा",
    "Full name": "पूर्ण नाव",
    "Phone": "फोन",
    "Email": "ईमेल",
    "Address": "पत्ता",
    "Delivery address": "पोहोचवण्याचा पत्ता",
    "Back to log in": "लॉग इनकडे परत",
    "My profile": "माझे प्रोफाइल",
    "Role": "भूमिका",
    "Admin": "प्रशासक",
    "Staff": "कर्मचारी",
    "Customer": "ग्राहक",
    "Change password": "पासवर्ड बदला",
    "Current password": "सध्याचा पासवर्ड",
    "New password": "नवीन पासवर्ड",
    "Error": "त्रुटी",
    "Go home": "मुख्यपृष्ठावर जा",

    # ---------------------------------------------------------------- common words
    "All": "सर्व",
    "Add": "जोडा",
    "Edit": "संपादन",
    "Delete": "हटवा",
    "Remove": "काढा",
    "Save": "जतन करा",
    "Cancel": "रद्द करा",
    "Print": "छापा",
    "Filter": "फिल्टर",
    "From": "पासून",
    "To": "पर्यंत",
    "Date": "दिनांक",
    "Today": "आज",
    "Notes": "टीप",
    "Name": "नाव",
    "Type": "प्रकार",
    "Status": "स्थिती",
    "Yes": "होय",
    "Other": "इतर",
    "Overdue": "थकीत",
    "Done": "पूर्ण",
    "Open": "बाकी",
    "Pending": "प्रलंबित",
    "Confirmed": "निश्चित",
    "Active": "सक्रिय",
    "Disabled": "बंद",
    "Hidden": "लपवलेले",
    "{y} y {m} m": "{y} वर्षे {m} महिने",
    "{m} m": "{m} महिने",

    # ---------------------------------------------------------------- dashboard
    "Farm dashboard": "गोठा डॅशबोर्ड",
    "{n} overdue": "{n} थकीत",
    "Active cattle": "सक्रिय जनावरे",
    "{n} female": "{n} मादी",
    "Milk today": "आजचे दूध",
    "{n} L this month": "या महिन्यात {n} लि.",
    "Pregnant": "गाभण",
    "Pending orders": "प्रलंबित ऑर्डर",
    "Farm at a glance": "गोठा एका नजरेत",
    "Deliveries due: {n}": "देय पोहोच: {n}",
    "Coming up": "लवकरच येणारे",
    "Calving": "वेत",
    "No calvings or vaccines due soon.": "लवकर कोणतेही वेत किंवा लसीकरण देय नाही.",
    "Recent events": "अलीकडील घटना",
    "Mark as given": "दिली म्हणून नोंदवा",
    "Given": "दिली",
    "Given: a later dose is recorded": "दिली: नंतरच्या मात्रेची नोंद आहे",
    "Recording the {vaccine} dose for {tag}, due on {date}.": "{tag} साठी {date} रोजी देय असलेल्या {vaccine} मात्रेची नोंद.",
    "Check the date given and the next due date, then save: the dose is then no longer shown as due.":
        "दिल्याची तारीख आणि पुढील देय तारीख तपासा, मग जतन करा: त्यानंतर ही मात्रा देय म्हणून दिसणार नाही.",
    "No events recorded yet.": "अजून कोणतीही नोंद नाही.",
    "Vaccinated": "लसीकरण केले",
    "Calf {tag}": "वासरू {tag}",
    "this month": "या महिन्यात",
    "Tasks this week": "या आठवड्यातील कामे",
    "Task": "काम",
    "Nothing scheduled for the next 7 days.": "पुढील 7 दिवसांत काहीही नियोजित नाही.",
    "Milk collected, last 14 days (litres)": "गेल्या 14 दिवसांचे दूध संकलन (लिटर)",
    "Daily milk in litres for the last 14 days": "गेल्या 14 दिवसांचे रोजचे दूध, लिटरमध्ये",
    "Highest day: {n} L.": "सर्वाधिक दिवस: {n} लि.",
    "Milk records": "दूध नोंदी",
    "Vaccinations due": "देय लसीकरण",
    "Nothing due in the next 14 days.": "पुढील 14 दिवसांत काहीही देय नाही.",

    # ---------------------------------------------------------------- tasks
    "Due": "देय दिनांक",
    "Animals": "जनावरे",
    "Assigned to": "जबाबदार",
    "Whole herd": "संपूर्ण कळप",
    "whole herd": "संपूर्ण कळप",
    "Delete this task?": "हे काम हटवायचे?",
    "Delete task": "काम हटवा",
    "New task": "नवीन काम",
    "Edit task": "काम संपादित करा",
    "My tasks": "माझी कामे",
    "To assign": "द्यायची बाकी",
    "Assigned": "दिलेली",
    "Submitted for review": "तपासणीसाठी सादर",
    "Needs rework": "पुन्हा करायचे",
    "Created": "तयार केले",
    "Submitted": "सादर केले",
    "Sent back for rework": "पुन्हा करण्यासाठी परत पाठवले",
    "Approved": "मंजूर",
    "Approve": "मंजूर करा",
    "Approved by": "मंजूर करणारे",
    "Review": "तपासा",
    "Submit": "सादर करा",
    "Submit again": "पुन्हा सादर करा",
    "Remark": "शेरा",
    "Last remark": "शेवटचा शेरा",
    "Remark: what should be put right?": "शेरा: काय दुरुस्त करायचे?",
    "Note (optional)": "टीप (ऐच्छिक)",
    "Note for the admin (optional)": "प्रशासकासाठी टीप (ऐच्छिक)",
    "History": "इतिहास",
    "No history recorded for this task.": "या कामाचा इतिहास नोंदलेला नाही.",
    "No tasks here.": "येथे कामे नाहीत.",
    "Nobody yet (To assign)": "अजून कोणी नाही (द्यायची बाकी)",
    "Nothing assigned to you right now.": "सध्या तुम्हाला कोणतेही काम दिलेले नाही.",
    "To do": "करायची कामे",
    "Waiting for approval": "मंजुरीच्या प्रतीक्षेत",
    "Waiting for review": "तपासणीच्या प्रतीक्षेत",
    "Recently approved": "अलीकडे मंजूर",
    "Staff member": "कर्मचारी",
    "All staff": "सर्व कर्मचारी",
    "disabled": "बंद",
    "{n} to assign": "{n} द्यायची बाकी",
    "{n} need rework": "{n} पुन्हा करायची",
    "waiting for review or to assign": "तपासणीच्या प्रतीक्षेत किंवा द्यायची बाकी",
    "sent back, due today or overdue": "परत पाठवलेली, आज देय किंवा थकीत",
    "Approved: {title}.": "मंजूर: {title}.",
    "Sent back for rework: {title}.": "पुन्हा करण्यासाठी परत पाठवले: {title}.",
    "Submitted for approval: {title}.": "मंजुरीसाठी सादर केले: {title}.",
    "An approved task cannot be changed.": "मंजूर झालेले काम बदलता येत नाही.",
    "This task is already submitted, or is not yours to submit.":
        "हे काम आधीच सादर केले आहे, किंवा ते सादर करणे तुमच्याकडे नाही.",
    "This task is not waiting for review.": "हे काम तपासणीच्या प्रतीक्षेत नाही.",
    "Write a remark: it tells the staff member what to put right.":
        "शेरा लिहा: कर्मचाऱ्याला काय दुरुस्त करायचे ते त्यातून कळते.",
    "Doing task {title} (due {date}).": "काम करत आहात: {title} (देय {date}).",
    "Check the details and save: the task is then submitted to the admin for approval.":
        "तपशील तपासा आणि जतन करा: त्यानंतर काम प्रशासकाकडे मंजुरीसाठी सादर होते.",
    "Opens the record form, filled in; saving it submits the task for approval":
        "भरलेला नोंद फॉर्म उघडतो; तो जतन केल्यावर काम मंजुरीसाठी सादर होते",
    "Put the record right first if needed (Records → Edit), then submit again.":
        "गरज असल्यास आधी नोंद दुरुस्त करा (नोंदी → संपादित करा), मग पुन्हा सादर करा.",
    "Red lines are farm events: vaccines due, expected calvings and your tasks.":
        "लाल ओळी गोठ्यातील घटना आहेत: देय लसी, अपेक्षित वेते आणि तुमची कामे.",
    "Staff submit their tasks; approve them here, or send them back with a remark. A task is done only once approved.":
        "कर्मचारी आपली कामे सादर करतात; ती येथे मंजूर करा, किंवा शेऱ्यासह परत पाठवा. मंजुरीनंतरच काम पूर्ण होते.",
    "Do the task, then submit it: the admin approves it or sends it back with a remark. For vaccination, health, "
    "feeding, breeding and milking tasks, Submit → opens the record form already filled in; saving it submits the task.":
        "काम करा, मग ते सादर करा: प्रशासक ते मंजूर करतात किंवा शेऱ्यासह परत पाठवतात. लसीकरण, आरोग्य, चारा, प्रजनन "
        "आणि दोहनाच्या कामांसाठी «सादर करा →» भरलेला नोंद फॉर्म उघडतो; तो जतन केल्यावर काम सादर होते.",
    "What": "काय",
    "Item": "वस्तू",
    "(vaccine, feed, treatment...)": "(लस, चारा, उपचार...)",
    "Title": "शीर्षक",
    "(blank = made from what and item)": "(रिकामे = «काय» आणि «वस्तू» वरून)",
    "Repeat": "पुनरावृत्ती",
    "Nobody yet": "अजून कोणी नाही",
    "Whole herd (all active animals)": "संपूर्ण कळप (सर्व सक्रिय जनावरे)",
    "(hold Ctrl or ⌘ to pick several; none = not about particular animals)":
        "(अनेक निवडण्यासाठी Ctrl किंवा ⌘ दाबून ठेवा; काहीच नाही = विशिष्ट जनावरासाठी नाही)",
    "For a havan, check the calendar: 🔥 Agni on Prithvi (earth) is the day for havan. "
    "You will be warned if the chosen day is not.":
        "हवनासाठी पंचांग पाहा: 🔥 अग्नी पृथ्वीवर असलेला दिवस हवनाचा. "
        "निवडलेला दिवस तसा नसल्यास तुम्हाला सूचना मिळेल.",
    "Save task": "काम जतन करा",
    "Please choose a date for the task.": "कृपया कामासाठी दिनांक निवडा.",
    "Task saved: {title}, {date}.": "काम जतन: {title}, {date}.",
    "Next one scheduled for {date}.": "पुढचे काम {date} रोजी ठरवले.",
    "{date}: {note}.": "{date}: {note}.",
    "Next day with Agni on earth: {date}.": "अग्नी पृथ्वीवर असलेला पुढचा दिवस: {date}.",
    "Task deleted.": "काम हटवले.",
    "Task: {title}": "काम: {title}",
    # kinds and repeats (TASK_KINDS, REPEATS in app.py)
    "Vaccination": "लसीकरण",
    "Health / deworming": "आरोग्य / जंतनाशक",
    "Breeding / AI": "प्रजनन / कृत्रिम रेतन",
    "Milking": "दोहन",
    "Havan / puja": "हवन / पूजा",
    "Does not repeat": "एकदाच",
    "Every day": "दररोज",
    "Every week": "दर आठवड्याला",
    "Every month": "दर महिन्याला",
    "Every year": "दरवर्षी",

    # ---------------------------------------------------------------- calendar
    "Hindu calendar": "हिंदू पंचांग",
    "Shaka": "शके",
    "Vikram Samvat": "विक्रम संवत",
    "27 Nakshatras": "27 नक्षत्रे",
    "Adhika": "अधिक",
    "amanta month (new moon to new moon)": "अमान्त महिना (अमावास्या ते अमावास्या)",
    "This is an extra (adhika) month: the sun does not change rashi during it.":
        "हा अधिक महिना आहे: या काळात सूर्य राशी बदलत नाही.",
    "Mon · Soma": "सोम",
    "Tue · Mangala": "मंगळ",
    "Wed · Budha": "बुध",
    "Thu · Guru": "गुरु",
    "Fri · Shukra": "शुक्र",
    "Sat · Shani": "शनि",
    "Sun · Ravi": "रवि",
    "Schedule a task on {day}": "{day} रोजी काम ठरवा",
    "ruled by {planet}": "स्वामी: {planet}",
    "Moon in {rashi}": "चंद्र {rashi} राशीत",
    "Agni": "अग्नी",
    "Agni Nakshatra": "अग्नी नक्षत्र",
    "Agni Nakshatra (Kathiri)": "अग्नी नक्षत्र (कत्तिरी)",
    "{time}, {date}": "{date}, {time}",
    # customers' city and pincode, the filters and sorting
    "Address (house, street, area)": "पत्ता (घर, रस्ता, परिसर)",
    "City": "शहर",
    "Pincode": "पिनकोड",
    "e.g. Sangli": "उदा. सांगली",
    "6 digits, like 416416": "6 अंक, उदा. 416416",
    "Please enter your address.": "कृपया तुमचा पत्ता भरा.",
    "Please enter your city.": "कृपया तुमचे शहर भरा.",
    "Please enter your pincode.": "कृपया तुमचा पिनकोड भरा.",
    "The pincode must be 6 digits, like 416416.": "पिनकोड 6 अंकी असावा, उदा. 416416.",
    "All cities": "सर्व शहरे",
    "e.g. 416 or 416416": "उदा. 416 किंवा 416416",
    "A whole pincode, or its first digits for an area": "पूर्ण पिनकोड, किंवा परिसरासाठी त्याचे सुरुवातीचे अंक",
    "Sort by": "क्रम",
    "Role and name": "भूमिका आणि नाव",
    "Newest first": "नवीन आधी",
    "Oldest first": "जुने आधी",
    "Clear": "साफ करा",
    "{n} accounts": "{n} खाती",
    "{n} account": "{n} खाते",
    "{n} orders": "{n} ऑर्डर",
    "{n} order": "{n} ऑर्डर",
    "{n} products": "{n} उत्पादने",
    "{n} product": "{n} उत्पादन",
    "{n} tasks": "{n} कामे",
    "{n} task": "{n} काम",
    "{n} subscriptions": "{n} सदस्यता",
    "{n} subscription": "{n} सदस्यता",
    "Everyone in {city}": "{city} मधील सर्व",
    "No orders found.": "ऑर्डर सापडल्या नाहीत.",
    "{date}, {time}": "{date}, {time}",
    "to": "ते",
    "Agni Nakshatra begins": "अग्नी नक्षत्र सुरू",
    "Agni Nakshatra ends": "अग्नी नक्षत्र समाप्त",
    "Agni moves when the tithi changes. Each day shows every place Agni stays from sunrise on that day to the next "
    "sunrise, with the exact start and end time of each (12-hour clock, farm time); a time after midnight also shows "
    "its date.":
        "तिथी बदलली की अग्नीवास बदलतो. प्रत्येक दिवशी त्या दिवसाच्या सूर्योदयापासून पुढच्या सूर्योदयापर्यंत अग्नी जिथे "
        "जिथे असतो ते, प्रत्येकाची नेमकी सुरू होण्याची आणि संपण्याची वेळ (12 तासांचे घड्याळ, गोठ्याची वेळ) यासह "
        "दाखवले आहे; मध्यरात्रीनंतरच्या वेळेसोबत तारीखही दिली आहे.",
    "Its first and last days show the time it begins and ends.":
        "त्याच्या पहिल्या आणि शेवटच्या दिवशी तो सुरू होण्याची आणि संपण्याची वेळ दाखवली आहे.",
    "Sun from Bharani pada 3 to Rohini pada 1": "सूर्य भरणीच्या तिसऱ्या चरणापासून रोहिणीच्या पहिल्या चरणापर्यंत",
    "Sunrise": "सूर्योदय",
    "{n} farm events": "गोठ्यातील {n} नोंदी",
    "{n} farm event": "गोठ्यातील {n} नोंद",
    "Tithi and nakshatra are shown as they stand at sunrise in {place}, calculated with the PyEphem astronomy "
    "library and the Lahiri ayanamsa; on days when a tithi or nakshatra changes near sunrise, check a local "
    "panchang for muhurta timing.":
        "तिथी आणि नक्षत्र {place} येथील सूर्योदयाच्या वेळी जसे असतात तसे दाखवले आहेत; ते PyEphem खगोलशास्त्र "
        "लायब्ररी आणि लाहिरी अयनांशाने काढले आहेत. ज्या दिवशी तिथी किंवा नक्षत्र सूर्योदयाजवळ बदलते, त्या "
        "दिवशी मुहूर्तासाठी स्थानिक पंचांग पाहा.",
    "Agni is the Agnivas used for havan: from the tithi and weekday, Agni is on earth (Prithvi, good for havan), "
    "in the sky (Akasha) or in the underworld (Patala), when havan is not advised.":
        "अग्नी म्हणजे हवनासाठी पाहिला जाणारा अग्निवास: तिथी आणि वारावरून अग्नी पृथ्वीवर (हवनासाठी शुभ), "
        "आकाशात किंवा पाताळात (हवन टाळावे) असतो.",
    "Days with an orange border fall in Agni Nakshatra (Kathiri), when the sun moves from Bharani pada 3 to "
    "Rohini pada 1, about 4 to 28 May.":
        "नारिंगी कडा असलेले दिवस अग्नी नक्षत्रात (कत्तिरी) येतात, जेव्हा सूर्य भरणीच्या तिसऱ्या चरणापासून "
        "रोहिणीच्या पहिल्या चरणापर्यंत जातो, साधारण 4 ते 28 मे.",
    "Red lines are farm events: vaccines due, expected calvings and scheduled tasks. Use + on a day to "
    "schedule a task.":
        "लाल ओळी गोठ्यातील नोंदी आहेत: देय लसी, अपेक्षित वेत आणि ठरवलेली कामे. काम ठरवण्यासाठी दिवसावरील "
        "+ वापरा.",
    "The year at a glance": "वर्ष एका नजरेत",
    "Month": "महिना",
    "Starts (Pratipada)": "सुरुवात (प्रतिपदा)",
    "Ends (Amavasya)": "शेवट (अमावास्या)",
    "Vaccine due: {tag} ({vaccine})": "लस देय: {tag} ({vaccine})",
    "Calving expected: {tag}": "अपेक्षित वेत: {tag}",
    "Nakshatras": "नक्षत्रे",
    "The 27 Nakshatras": "27 नक्षत्रे",
    "Today ({day}, at sunrise)": "आज ({day}, सूर्योदयाला)",
    "Nakshatra": "नक्षत्र",
    "nakshatra": "नक्षत्र",
    "pada": "चरण",
    "Span (sidereal)": "विस्तार (निरयन)",
    "Rashi": "राशी",
    "Ruling planet": "स्वामी ग्रह",
    "Deity": "देवता",
    "Symbol": "प्रतीक",
    "Each nakshatra spans 13°20′ of the zodiac and has four padas of 3°20′. Some nakshatras cross from one "
    "rashi into the next; the rashi shown is where it begins.":
        "प्रत्येक नक्षत्र राशिचक्राचा 13°20′ भाग व्यापते आणि त्याचे 3°20′ चे चार चरण असतात. काही नक्षत्रे "
        "एका राशीतून पुढच्या राशीत जातात; दाखवलेली राशी नक्षत्र जिथे सुरू होते ती आहे.",
    # paksha, tithi, weekday, rashi (panchang.py)
    "Shukla": "शुक्ल", "Krishna": "कृष्ण",
    "Pratipada": "प्रतिपदा", "Dwitiya": "द्वितीया", "Tritiya": "तृतीया", "Chaturthi": "चतुर्थी",
    "Panchami": "पंचमी", "Shashthi": "षष्ठी", "Saptami": "सप्तमी", "Ashtami": "अष्टमी", "Navami": "नवमी",
    "Dashami": "दशमी", "Ekadashi": "एकादशी", "Dwadashi": "द्वादशी", "Trayodashi": "त्रयोदशी",
    "Chaturdashi": "चतुर्दशी", "Purnima": "पौर्णिमा", "Amavasya": "अमावास्या",
    "Somavara": "सोमवार", "Mangalavara": "मंगळवार", "Budhavara": "बुधवार", "Guruvara": "गुरुवार",
    "Shukravara": "शुक्रवार", "Shanivara": "शनिवार", "Ravivara": "रविवार",
    "Mesha": "मेष", "Vrishabha": "वृषभ", "Mithuna": "मिथुन", "Karka": "कर्क", "Simha": "सिंह",
    "Kanya": "कन्या", "Tula": "तूळ", "Vrishchika": "वृश्चिक", "Dhanu": "धनु", "Makara": "मकर",
    "Kumbha": "कुंभ", "Meena": "मीन",
    # Agnivas notes (panchang.AGNIVAS)
    "Agni on earth: good for havan": "अग्नी पृथ्वीवर: हवनासाठी शुभ",
    "Agni in the sky: havan not advised (prana-nasha)": "अग्नी आकाशात: हवन टाळावे (प्राणनाश)",
    "Agni in the underworld: havan not advised (artha-nasha)": "अग्नी पाताळात: हवन टाळावे (अर्थनाश)",
    # nakshatra planets, deities and symbols (panchang.NAKSHATRAS)
    "Ketu": "केतू", "Venus": "शुक्र", "Sun": "सूर्य", "Moon": "चंद्र", "Mars": "मंगळ", "Rahu": "राहू",
    "Jupiter": "गुरू", "Saturn": "शनी", "Mercury": "बुध",
    "Ashwini Kumaras": "अश्विनीकुमार", "Yama": "यम", "Brahma (Prajapati)": "ब्रह्मा (प्रजापती)",
    "Soma": "सोम", "Rudra": "रुद्र", "Aditi": "अदिती", "Brihaspati": "बृहस्पती", "Nagas": "नाग",
    "Pitris": "पितर", "Bhaga": "भग", "Aryaman": "अर्यमा", "Savitr": "सविता", "Vishvakarma": "विश्वकर्मा",
    "Vayu": "वायू", "Indra and Agni": "इंद्र आणि अग्नी", "Mitra": "मित्र", "Indra": "इंद्र",
    "Nirriti": "निऋती", "Apas": "आप (जल)", "Vishvedevas": "विश्वेदेव", "Vishnu": "विष्णू",
    "Eight Vasus": "अष्टवसू", "Varuna": "वरुण", "Aja Ekapada": "अज एकपाद", "Ahirbudhnya": "अहिर्बुध्न्य",
    "Pushan": "पूषा",
    "Horse's head": "घोड्याचे मस्तक", "Yoni": "योनी", "Razor / flame": "वस्तरा / ज्योत", "Chariot": "रथ",
    "Deer's head": "हरणाचे मस्तक", "Teardrop": "अश्रुबिंदू", "Quiver of arrows": "भाता",
    "Cow's udder": "गाईची कास", "Coiled serpent": "वेटोळे घातलेला साप", "Royal throne": "राजसिंहासन",
    "Front legs of a bed": "पलंगाचे पुढचे पाय", "Back legs of a bed": "पलंगाचे मागचे पाय", "Hand": "हात",
    "Bright jewel": "तेजस्वी रत्न", "Young shoot": "कोवळा अंकुर", "Triumphal arch": "विजयतोरण",
    "Lotus": "कमळ", "Earring": "कुंडल", "Bunch of roots": "मुळांचा झुपका", "Winnowing fan": "सूप",
    "Elephant tusk": "हत्तीचा दात", "Ear": "कान", "Drum": "ढोल", "Empty circle": "रिकामे वर्तुळ",
    "Front of a funeral cot": "तिरडीचा पुढचा भाग", "Back of a funeral cot": "तिरडीचा मागचा भाग",
    "Fish": "मासा",

    # ---------------------------------------------------------------- cattle
    "Cattle register": "जनावरांची नोंदवही",
    "Add animal": "जनावर जोडा",
    "Search tag, name or breed": "टॅग, नाव किंवा जात शोधा",
    "{n} animals": "{n} जनावरे",
    "{n} animal": "{n} जनावर",
    "Tag": "टॅग",
    "Breed": "जात",
    "Sex": "लिंग",
    "Age": "वय",
    "Weight (kg)": "वजन (किलो)",
    "Delete {animal} and all its health, vaccination, feeding, breeding and milk records? "
    "This cannot be undone.":
        "{animal} आणि त्याच्या सर्व आरोग्य, लसीकरण, चारा, प्रजनन व दूध नोंदी हटवायच्या? "
        "हे परत करता येणार नाही.",
    "No animals found.": "जनावरे सापडली नाहीत.",
    "Edit {tag}": "{tag} संपादित करा",
    "Tag number": "टॅग क्रमांक",
    "Date of birth": "जन्मतारीख",
    "Colour / markings": "रंग / खुणा",
    "Source": "स्रोत",
    "Purchase date": "खरेदी दिनांक",
    "Purchase price (₹)": "खरेदी किंमत (₹)",
    "Mother (dam)": "आई",
    "Unknown / not on farm": "माहीत नाही / गोठ्यात नाही",
    "Father (sire / semen)": "वडील (वळू / वीर्य)",
    "Photo": "फोटो",
    "Delete this animal and all its records?": "हे जनावर आणि त्याच्या सर्व नोंदी हटवायच्या?",
    "Photo of {tag}": "{tag} चा फोटो",
    "Born": "जन्म",
    "Colour": "रंग",
    "Weight": "वजन",
    "Mother": "आई",
    "Father": "वडील",
    "Calves": "वासरे",
    "Milk, 30 days": "दूध, 30 दिवस",
    "{litres} L over {days} days": "{days} दिवसांत {litres} लि.",
    "L/day": "लि./दिवस",
    "All tasks": "सर्व कामे",
    "No open tasks for this animal.": "या जनावरासाठी बाकी कामे नाहीत.",
    "No records yet.": "अजून नोंदी नाहीत.",
    "Tag number is required.": "टॅग क्रमांक आवश्यक आहे.",
    "Another animal already has that tag number.": "हा टॅग क्रमांक दुसऱ्या जनावराला आधीच दिला आहे.",
    "Animal saved.": "जनावर जतन केले.",
    "Animal and all its records deleted.": "जनावर आणि त्याच्या सर्व नोंदी हटवल्या.",
    "The animal is saved. The photo is not: use a JPG, PNG, WebP or GIF picture.":
        "जनावराची नोंद जतन झाली. फोटो जतन झाला नाही: JPG, PNG, WebP किंवा GIF प्रकारचा फोटो वापरा.",
    "Choose the file again: the browser does not keep it after an error.":
        "फाइल पुन्हा निवडा: चूक झाल्यावर ब्राउझर ती लक्षात ठेवत नाही.",
    # types, sexes, statuses, sources (app.py)
    "Cow": "गाय", "Buffalo": "म्हैस", "Bull": "वळू", "Ox": "बैल", "Calf": "वासरू", "Heifer": "कालवड",
    "Female": "मादी", "Male": "नर",
    "Sold": "विकले", "Dead": "मृत",
    "Born on farm": "गोठ्यात जन्म", "Purchased": "खरेदी", "Donated": "दान",
    # breeds (BREEDS)
    "Gir": "गीर", "Sahiwal": "साहिवाल", "Red Sindhi": "लाल सिंधी", "Tharparkar": "थारपारकर",
    "Khillar": "खिल्लार", "Deoni": "देवणी", "Kankrej": "कांकरेज", "Ongole": "ओंगोल", "Hallikar": "हल्लीकर",
    "HF Cross": "HF संकरित", "Jersey Cross": "जर्सी संकरित", "Murrah": "मुर्रा", "Mehsana": "मेहसाणा",
    "Jaffarabadi": "जाफराबादी", "Pandharpuri": "पंढरपुरी", "Rathi": "राठी", "Hariana": "हरियाणा",

    # ---------------------------------------------------------------- records
    "Add {what}": "{what} जोडा",
    "Edit {what}": "{what} संपादित करा",
    "All animals": "सर्व जनावरे",
    "Animal": "जनावर",
    "Milk": "दूध",
    "Delete this record?": "ही नोंद हटवायची?",
    "No records.": "नोंदी नाहीत.",
    "(hold Ctrl or ⌘ to pick several for a group entry)": "(गट नोंदीसाठी अनेक निवडायला Ctrl किंवा ⌘ दाबून ठेवा)",
    "Please choose an animal and fill the required fields.": "कृपया जनावर निवडा आणि आवश्यक माहिती भरा.",
    "Saved {n} {what}.": "{what} जतन: {n}.",
    "Record deleted.": "नोंद हटवली.",
    # RECORDS titles, record names (one and several), field labels and choices
    "Health records": "आरोग्य नोंदी",
    "Feeding records": "चारा नोंदी",
    "Breeding records": "प्रजनन नोंदी",
    "health record": "आरोग्य नोंद", "health records": "आरोग्य नोंदी",
    "vaccination": "लसीकरण", "vaccinations": "लसीकरणे",
    "feeding record": "चारा नोंद", "feeding records": "चारा नोंदी",
    "breeding record": "प्रजनन नोंद", "breeding records": "प्रजनन नोंदी",
    "milk record": "दूध नोंद", "milk records": "दूध नोंदी",
    "Diagnosis / symptoms": "निदान / लक्षणे",
    "Treatment / medicine": "उपचार / औषध",
    "Vet name": "पशुवैद्याचे नाव",
    "Cost (₹)": "खर्च (₹)",
    "Date given": "दिलेला दिनांक",
    "Vaccine": "लस",
    "Dose": "मात्रा",
    "Next due": "पुढील देय",
    "Given by": "कोणी दिली",
    "Feed": "चारा",
    "Quantity (kg)": "प्रमाण (किलो)",
    "Service date": "रेतन दिनांक",
    "Method": "पद्धत",
    "Bull / semen ID": "वळू / वीर्य क्रमांक",
    "Technician": "तंत्रज्ञ",
    "Pregnancy": "गर्भधारणा",
    "Expected calving (blank = auto)": "अपेक्षित वेत (रिकामे = आपोआप)",
    "Expected calving": "अपेक्षित वेत",
    "Actual calving": "प्रत्यक्ष वेत",
    "Calf tag no.": "वासराचा टॅग क्र.",
    "Session": "वेळ",
    "Litres": "लिटर",
    "Check-up": "तपासणी", "Illness": "आजार", "Treatment": "उपचार", "Deworming": "जंतनाशक",
    "Injury": "जखम", "Surgery": "शस्त्रक्रिया",
    "FMD (Foot and Mouth)": "FMD (लाळ्या खुरकुत)", "HS (Haemorrhagic Septicaemia)": "HS (घटसर्प)",
    "BQ (Black Quarter)": "BQ (फऱ्या)", "Brucellosis": "ब्रुसेलोसिस", "Theileriosis": "थायलेरियासिस",
    "Lumpy Skin Disease": "लम्पी त्वचा रोग", "Anthrax": "अँथ्रॅक्स (काळपुळी)", "Rabies": "रेबीज",
    "Green fodder": "हिरवा चारा", "Dry fodder": "कोरडा चारा", "Silage": "मुरघास", "Concentrate": "खुराक",
    "Cattle feed pellets": "पशुखाद्य गोळ्या", "Oil cake": "पेंड", "Mineral mixture": "खनिज मिश्रण",
    "Artificial insemination": "कृत्रिम रेतन", "Natural service": "नैसर्गिक रेतन",
    "Not pregnant": "गाभण नाही",
    "Morning": "सकाळ", "Evening": "संध्याकाळ",

    # ---------------------------------------------------------------- shop and orders
    "Farm-fresh dairy shop": "गोठ्यातील ताज्या दुग्धपदार्थांचे दुकान",
    "Cart": "कार्ट",
    "{n} in stock": "{n} साठ्यात",
    "Quantity": "प्रमाण",
    "Add to cart": "कार्टमध्ये टाका",
    "No products yet.": "अजून उत्पादने नाहीत.",
    "Your cart": "तुमची कार्ट",
    "Product": "उत्पादन",
    "Price": "किंमत",
    "Subtotal": "उप-एकूण",
    "Quantity of {product}": "{product} चे प्रमाण",
    "Remove {product} from cart": "{product} कार्टमधून काढा",
    "Total": "एकूण",
    "Update quantities": "प्रमाण अद्ययावत करा",
    "Set a quantity to 0 to remove it.": "काढण्यासाठी प्रमाण 0 करा.",
    "Delivery details": "पोहोचवण्याची माहिती",
    "Place order": "ऑर्डर द्या",
    "Pay on delivery. Phone and address are required.": "घरपोच मिळाल्यावर पैसे द्या. फोन आणि पत्ता आवश्यक आहेत.",
    "Your cart is empty.": "तुमची कार्ट रिकामी आहे.",
    "Browse products": "उत्पादने पाहा",
    "Orders": "ऑर्डर",
    "Change status": "स्थिती बदला",
    "No orders yet.": "अजून ऑर्डर नाहीत.",
    "Placed": "दिली",
    "Qty": "प्रमाण",
    "Total (pay on delivery)": "एकूण (घरपोच मिळाल्यावर पैसे)",
    "Back to orders": "ऑर्डरकडे परत",
    "Delivered": "पोहोचवले",
    "Cancelled": "रद्द",
    "Category": "वर्ग",
    "Unit": "एकक",
    "Stock": "साठा",
    "Listed": "दुकानात",
    "Add product": "उत्पादन जोडा",
    "Edit {name}": "{name} संपादित करा",
    "Price (₹)": "किंमत (₹)",
    "Show in shop": "दुकानात दाखवा",
    "Description": "वर्णन",
    "Added {product} to your cart.": "{product} कार्टमध्ये टाकले.",
    "Removed {product} from your cart.": "{product} कार्टमधून काढले.",
    "the item": "ही वस्तू",
    "Please enter a phone number of 10 to 13 digits.": "कृपया 10 ते 13 अंकी फोन नंबर भरा.",
    "Not enough stock for: {products}": "पुरेसा साठा नाही: {products}",
    "Order #{id} placed. We will confirm it soon.": "ऑर्डर #{id} दिली. आम्ही लवकरच ती निश्चित करू.",
    "Order #{id} marked {status}.": "ऑर्डर #{id}: {status}.",
    "Price and stock must be numbers.": "किंमत आणि साठा अंकात असावेत.",
    "Product saved.": "उत्पादन जतन केले.",
    # product categories (PRODUCT_CATEGORIES)
    "Ghee": "तूप", "Curd & Buttermilk": "दही व ताक", "Paneer": "पनीर", "Butter": "लोणी", "Sweets": "मिठाई",
    "Gomutra & Ayurvedic": "गोमूत्र व आयुर्वेदिक", "Organic manure": "सेंद्रिय खत",

    # ---------------------------------------------------------------- users
    "Add user": "वापरकर्ता जोडा",
    "Edit user": "वापरकर्ता संपादित करा",
    "Admins": "प्रशासक",
    "Farm staff": "गोठा कर्मचारी",
    "Customers": "ग्राहक",
    "Joined": "सामील",
    "Admins manage everything including users. Farm staff manage cattle, records, products and orders. "
    "Customers can only shop and see the calendar.":
        "प्रशासक वापरकर्त्यांसह सर्व काही सांभाळतात. गोठा कर्मचारी जनावरे, नोंदी, उत्पादने आणि ऑर्डर "
        "सांभाळतात. ग्राहक फक्त खरेदी करू शकतात आणि पंचांग पाहू शकतात.",
    "Add staff member": "कर्मचारी जोडा",
    "Passwords are set when a staff account is added and changed by their owner on My profile. "
    "An admin can reset only a staff member's password. Nobody can see a password.":
        "कर्मचाऱ्याचे खाते जोडताना पासवर्ड ठरवला जातो आणि तो त्याचा मालक «माझे प्रोफाइल» वर बदलतो. "
        "प्रशासक फक्त कर्मचाऱ्याचा पासवर्ड नव्याने ठरवू शकतो. कोणालाही पासवर्ड दिसत नाही.",
    "Reset password": "पासवर्ड नव्याने ठरवा",
    "For a staff member who has forgotten their password. Give them the new one; they can change it on My profile.":
        "पासवर्ड विसरलेल्या कर्मचाऱ्यासाठी. त्यांना नवीन पासवर्ड सांगा; ते तो «माझे प्रोफाइल» वर बदलू शकतात.",
    "Confirm new password": "नवीन पासवर्ड पुन्हा लिहा",
    "The two passwords do not match.": "दोन्ही पासवर्ड जुळत नाहीत.",
    "Password reset for {name}. Give them the new password; they can change it on My profile.":
        "{name} यांचा पासवर्ड नव्याने ठरवला. त्यांना नवीन पासवर्ड सांगा; ते तो «माझे प्रोफाइल» वर बदलू शकतात.",
    "Account active (can log in)": "खाते सक्रिय (लॉग इन करू शकतो)",
    "Wrong username or password, or the account is disabled.":
        "वापरकर्ता नाव किंवा पासवर्ड चुकीचा आहे, किंवा खाते बंद आहे.",
    "Password must be at least 6 characters.": "पासवर्ड किमान 6 अक्षरांचा असावा.",
    "That username is taken.": "हे वापरकर्ता नाव आधीच घेतले आहे.",
    "Welcome! Your account is ready.": "स्वागत आहे! तुमचे खाते तयार आहे.",
    "New password must be at least 6 characters.": "नवीन पासवर्ड किमान 6 अक्षरांचा असावा.",
    "Profile saved.": "प्रोफाइल जतन केले.",
    "You cannot remove your own admin access.": "तुम्ही स्वतःचा प्रशासक प्रवेश काढू शकत नाही.",
    "User saved.": "वापरकर्ता जतन केला.",
    "Delete user": "वापरकर्ता हटवा",
    "Delete the account of {name}? This cannot be undone.": "{name} यांचे खाते हटवायचे? हे परत करता येणार नाही.",
    "litre, kg, 500 g jar": "लिटर, किलो, 500 ग्रॅम बरणी",
    "Account of {name} deleted.": "{name} यांचे खाते हटवले.",
    "You cannot delete your own account.": "तुम्ही स्वतःचे खाते हटवू शकत नाही.",
    "Please log in to continue.": "पुढे जाण्यासाठी कृपया लॉग इन करा.",
    # the milk cutoff on Milk Settings
    "Cutoff for tomorrow's changes": "उद्याच्या बदलांची अंतिम वेळ",
    "Customers can change tomorrow's milk until": "ग्राहक उद्याचे दूध या वेळेपर्यंत बदलू शकतात",
    "Now: {time}. Days after tomorrow can be changed any time.": "सध्या: {time}. परवापासूनचे दिवस कधीही बदलता येतात.",
    "Choose a time from 12:00 noon to 11:30 PM, in steps of 5 minutes.":
        "दुपारी 12:00 ते रात्री 11:30 दरम्यान, 5 मिनिटांच्या टप्प्यांत वेळ निवडा.",
    "Cutoff saved: changes for tomorrow close at {time}.": "अंतिम वेळ जतन केली: उद्याचे बदल {time} ला बंद होतील.",
    "Changes for tomorrow closed at {time}.": "उद्याचे बदल {time} ला बंद झाले.",
    "We could not confirm that this was saved. Please check before trying again.":
        "हे जतन झाले की नाही याची खात्री करता आली नाही. पुन्हा प्रयत्न करण्यापूर्वी कृपया तपासा.",
    "Kept: milk bills": "ठेवले: दुधाची बिले",
    "Kept: orders": "ठेवले: ऑर्डर",
    "This account has records that are kept. Untick Account active to stop them logging in.":
        "या खात्याच्या नोंदी जपून ठेवल्या जातात. लॉग इन थांबवण्यासाठी «खाते सक्रिय» वरील खूण काढा.",
    "{name} has {n} orders, so the account is kept for the order history. "
    "Untick 'Account active' to stop them logging in.":
        "{name} यांच्या {n} ऑर्डर आहेत, म्हणून ऑर्डरच्या इतिहासासाठी खाते ठेवले आहे. "
        "लॉग इन थांबवण्यासाठी «खाते सक्रिय» मधील खूण काढा.",
    "A customer with orders cannot be deleted, so the order history stays complete; untick Account active instead.":
        "ऑर्डर असलेल्या ग्राहकाचे खाते हटवता येत नाही, जेणेकरून ऑर्डरचा इतिहास पूर्ण राहील; त्याऐवजी "
        "«खाते सक्रिय» मधील खूण काढा.",

    # ---------------------------------------------------------------- errors
    "Form expired, please go back and try again.": "फॉर्मची वेळ संपली, कृपया मागे जाऊन पुन्हा प्रयत्न करा.",
    "You don't have access to this page.": "हे पान पाहण्याची तुम्हाला परवानगी नाही.",
    "Page not found.": "पान सापडले नाही.",
    "Some of the values entered are not valid. Please go back and check dates and numbers.":
        "भरलेली काही माहिती योग्य नाही. कृपया मागे जाऊन दिनांक आणि अंक तपासा.",
    # bulk import and Excel export
    "Import from a file": "फाइलमधून आयात करा",
    "What the file holds": "फाइलमध्ये काय आहे",
    "File (.csv or .xlsx, up to 5 MB)": "फाइल (.csv किंवा .xlsx, 5 MB पर्यंत)",
    "Animals are matched by their tag number. Every row is checked first and you see a preview: nothing is saved until you click Confirm import.": "जनावरे त्यांच्या टॅग क्रमांकावरून ओळखली जातात. आधी प्रत्येक ओळ तपासली जाते आणि तुम्हाला पूर्वावलोकन दिसते: तुम्ही \"आयात निश्चित करा\" वर क्लिक करेपर्यंत काहीही जतन होत नाही.",
    "Up to {n} rows per file.": "एका फाइलमध्ये {n} ओळींपर्यंत.",
    "Check the file": "फाइल तपासा",
    "Download template": "नमुना फाइल डाउनलोड करा",
    "An Excel file with the right column names, an example row and an Instructions sheet. Fill it in, then upload it here as .xlsx or as CSV UTF-8.": "योग्य स्तंभ नावे, एक उदाहरण ओळ आणि सूचना पत्रक असलेली Excel फाइल. ती भरा आणि .xlsx किंवा CSV UTF-8 म्हणून येथे अपलोड करा.",
    "Check the import": "आयात तपासा",
    "{n} rows": "{n} ओळी",
    "{n} row": "{n} ओळ",
    "{n} ready to import": "{n} आयातीसाठी तयार",
    "{n} with problems, will be skipped": "{n} मध्ये त्रुटी, वगळल्या जातील",
    "Columns not used": "न वापरलेले स्तंभ",
    "Columns with nothing filled in": "काहीही न भरलेले स्तंभ",
    "Showing {shown} of {n} rows, including every row with a problem. All rows have been checked.": "{n} पैकी {shown} ओळी दाखवल्या आहेत, त्रुटी असलेल्या सर्व ओळींसह. सर्व ओळी तपासल्या आहेत.",
    "Nothing has been saved yet.": "अजून काहीही जतन केलेले नाही.",
    "Confirm import": "आयात निश्चित करा",
    "Row": "ओळ",
    "Problems": "त्रुटी",
    "OK": "ठीक",
    "Import finished": "आयात पूर्ण",
    "{n} imported, {m} skipped": "{n} आयात केल्या, {m} वगळल्या",
    "Download the skipped rows (CSV)": "वगळलेल्या ओळी डाउनलोड करा (CSV)",
    "Import another file": "दुसरी फाइल आयात करा",
    "The CSV has each skipped row with the reason in the last column. Fix the rows and import the file again: the Row and Problems columns are left out.": "CSV मध्ये प्रत्येक वगळलेली ओळ आणि शेवटच्या स्तंभात तिचे कारण आहे. ओळी दुरुस्त करा आणि फाइल पुन्हा आयात करा: ओळ आणि त्रुटी हे स्तंभ विचारात घेतले जात नाहीत.",
    "Import CSV": "CSV आयात करा",
    "Export to Excel": "Excel मध्ये निर्यात करा",
    "This preview has expired. Please upload the file again.": "हे पूर्वावलोकन कालबाह्य झाले आहे. कृपया फाइल पुन्हा अपलोड करा.",
    "This file has already been imported.": "ही फाइल आधीच आयात झाली आहे.",
    "Nothing was imported: the database refused one of the rows. Please check the file and try again.": "काहीही आयात झाले नाही: डेटाबेसने एक ओळ नाकारली. कृपया फाइल तपासा आणि पुन्हा प्रयत्न करा.",
    "The file is too big: the limit is 5 MB.": "फाइल खूप मोठी आहे: मर्यादा 5 MB आहे.",
    "Choose a file to import.": "आयात करण्यासाठी फाइल निवडा.",
    "Choose a .csv or .xlsx file.": ".csv किंवा .xlsx फाइल निवडा.",
    "The file is empty.": "फाइल रिकामी आहे.",
    "The file is larger than 5 MB.": "फाइल 5 MB पेक्षा मोठी आहे.",
    "The file has more than {n} rows. Please split it into smaller files.": "फाइलमध्ये {n} पेक्षा जास्त ओळी आहेत. कृपया ती लहान फाइलींमध्ये विभागा.",
    "The file has column names but no rows under them.": "फाइलमध्ये स्तंभांची नावे आहेत पण त्याखाली ओळी नाहीत.",
    "The file could not be read as CSV.": "फाइल CSV म्हणून वाचता आली नाही.",
    "The Excel file is too large once unpacked.": "उघडल्यानंतर ही Excel फाइल खूप मोठी होते.",
    "The file is not a valid Excel .xlsx file.": "ही वैध Excel .xlsx फाइल नाही.",
    "The column {name} appears twice.": "{name} हा स्तंभ दोनदा आहे.",
    "Required column missing: {col}.": "आवश्यक स्तंभ नाही: {col}.",
    "{col}: required.": "{col}: आवश्यक.",
    "{col}: longer than {n} characters.": "{col}: {n} अक्षरांपेक्षा लांब.",
    "{col}: {value} starts with {char}, which a spreadsheet would run as a formula.": "{col}: {value} ची सुरुवात {char} ने होते, जे स्प्रेडशीट सूत्र म्हणून चालवेल.",
    "{col}: {value} is not a date written YYYY-MM-DD.": "{col}: {value} ही YYYY-MM-DD स्वरूपातील तारीख नाही.",
    "{col}: {value} is not a number (0 or more).": "{col}: {value} ही संख्या नाही (0 किंवा जास्त).",
    "{col}: {value} is too large.": "{col}: {value} खूप मोठे आहे.",
    "{col}: {value} is not one of the choices ({options}).": "{col}: {value} हा पर्याय नाही ({options}).",
    "Tag {tag}: no animal with this tag number in the register.": "टॅग {tag}: या टॅग क्रमांकाचे जनावर नोंदवहीत नाही.",
    "Tag {tag}: an animal with this tag number is already in the register.": "टॅग {tag}: या टॅग क्रमांकाचे जनावर आधीच नोंदवहीत आहे.",
    "Tag {tag} appears more than once in this file (rows {rows}).": "टॅग {tag} या फाइलमध्ये एकापेक्षा जास्त वेळा आहे (ओळी {rows}).",
    "{col}: an animal can't be its own mother.": "{col}: जनावर स्वतःचीच आई असू शकत नाही.",
    "{col}: {tag} is not a female.": "{col}: {tag} मादी नाही.",
    "{col}: {tag} appears more than once in this file.": "{col}: {tag} या फाइलमध्ये एकापेक्षा जास्त वेळा आहे.",
    "{n} records": "{n} नोंदी",
    "{n} record": "{n} नोंद",
    "This file has the columns of {right}, not {chosen}, so it is checked as {right}.":
        "या फाइलमध्ये {chosen} ऐवजी {right} चे स्तंभ आहेत, म्हणून ती {right} म्हणून तपासली आहे.",
    "{col}: no animal with tag {tag} in the register or in this file.": "{col}: टॅग {tag} चे जनावर नोंदवहीत किंवा या फाइलमध्ये नाही.",
    "{col}: the row for {tag} has problems, so it won't be imported.": "{col}: {tag} च्या ओळीत त्रुटी आहेत, त्यामुळे ही ओळ आयात होणार नाही.",
    "A new tag number, not used by another animal.": "नवीन टॅग क्रमांक, जो दुसऱ्या जनावराला दिलेला नाही.",
    "Tag number of an animal already in the register.": "नोंदवहीत आधीपासून असलेल्या जनावराचा टॅग क्रमांक.",
    "Tag number of the mother: an animal in the register or a female in this file.": "आईचा टॅग क्रमांक: नोंदवहीतील जनावर किंवा या फाइलमधील मादी.",
    "Date, written YYYY-MM-DD.": "तारीख, YYYY-MM-DD स्वरूपात.",
    "Number, 0 or more, for example 12.5.": "संख्या, 0 किंवा जास्त, उदा. 12.5.",
    "One of: {options}.": "यापैकी एक: {options}.",
    "Blank means {value}.": "रिकामे ठेवल्यास {value}.",
    "Blank: not recorded.": "रिकामे: नोंद नाही.",
    "Text, for example: {examples}.": "मजकूर, उदा.: {examples}.",
    "Text.": "मजकूर.",
    "Blank: worked out from the service date (283 days; 310 for buffaloes).": "रिकामे ठेवल्यास रेतनाच्या तारखेवरून काढली जाते (283 दिवस; म्हशींसाठी 310).",
    "Choose one of the values in the list.": "यादीतील एक मूल्य निवडा.",
    "Instructions": "सूचना",
    "Required": "आवश्यक",
    "Optional": "ऐच्छिक",
    "Column": "स्तंभ",
    "Required?": "आवश्यक?",
    "What to enter": "काय भरावे",
    "Row 2 of the first sheet is an example: replace it with your own rows or delete it.": "पहिल्या पत्रकातील ओळ 2 हे उदाहरण आहे: त्याऐवजी तुमच्या ओळी भरा किंवा ती काढून टाका.",
    "Animals are matched by their tag number.": "जनावरे त्यांच्या टॅग क्रमांकावरून ओळखली जातात.",
    "Dates are written YYYY-MM-DD, for example {example}. Date cells formatted by Excel are fine too.": "तारखा YYYY-MM-DD स्वरूपात लिहा, उदा. {example}. Excel मध्ये तारीख म्हणून ठेवलेले सेलही चालतात.",
    "Save the file as Excel (.xlsx) or as CSV UTF-8, up to 5 MB, and upload it on the Import page. Nothing is saved until you check the preview and click Confirm import.": "फाइल Excel (.xlsx) किंवा CSV UTF-8 म्हणून, 5 MB पर्यंत, जतन करा आणि आयात पानावर अपलोड करा. पूर्वावलोकन तपासून \"आयात निश्चित करा\" वर क्लिक करेपर्यंत काहीही जतन होत नाही.",
    # menu, Back button, breadcrumbs, pages of a list, dashboard and profile
    "Skip to content": "मुख्य मजकुराकडे जा",
    "Main menu": "मुख्य मेनू",
    "Menu": "मेनू",
    "Back": "मागे",
    "You are here": "तुम्ही येथे आहात",
    "Back to top": "वर जा",
    "Pages": "पाने",
    "Showing {first}–{last} of {n}": "{n} पैकी {first}–{last} दाखवले आहेत",
    "Previous": "मागील",
    "Next": "पुढील",
    "Page {n}": "पान {n}",
    "Search": "शोधा",
    "Actions": "क्रिया",
    "Order number or customer": "ऑर्डर क्रमांक किंवा ग्राहक",
    "Product or category": "उत्पादन किंवा प्रकार",
    "Name, username, phone or email": "नाव, वापरकर्तानाव, फोन किंवा ईमेल",
    "No users found.": "वापरकर्ते सापडले नाहीत.",
    "Status of order #{n}": "ऑर्डर #{n} ची स्थिती",
    "View all": "सर्व पहा",
    "Quick actions": "झटपट कामे",
    "Add cattle": "जनावर जोडा",
    "Add record": "नोंद जोडा",
    "Reports": "अहवाल",
    "About this animal": "या जनावराविषयी",
    "Overview": "सारांश",
    "No photo": "फोटो नाही",
    "The latest 10.": "नवीनतम 10.",
    "About the farm": "गोठ्याविषयी",
    "Questions about an order, a visit to the farm or a regular delivery? Get in touch.": "ऑर्डर, गोठ्याला भेट किंवा नियमित डिलिव्हरीबद्दल प्रश्न आहेत? आमच्याशी संपर्क साधा.",

    # ---------------------------------------------------------------- breeding reminders (services/breeding.py)
    "Breeding reminders": "प्रजनन स्मरणपत्रे",
    "No heat watch, pregnancy check or drying off due today.": "आज माज पाहणे, गर्भ तपासणी किंवा आटवणे बाकी नाही.",
    "Watch for heat": "माज पाहा",
    "Pregnancy check due": "गर्भ तपासणी करायची आहे",
    "Start drying off": "आटवणे सुरू करा",
    "Completely dry, stop milking": "पूर्ण आटवा, दूध काढणे बंद करा",
    "Re-inseminate": "पुन्हा रेतन करा",
    "Day {n} after service ({date})": "रेतनानंतर {n} वा दिवस ({date})",
    "Main day": "मुख्य दिवस",
    "Watch {start} to {end}; main day {main}": "{start} ते {end} पाहा; मुख्य दिवस {main}",
    "Service {date}; expected calving {calving}": "रेतन {date}; अपेक्षित वेत {calving}",
    "Heat observed?": "माज दिसला?",
    "No": "नाही",
    "Inseminated": "रेतन झाले",
    "Open (not pregnant)": "रिकामी (गाभण नाही)",
    "Calved": "व्यायली",
    "Drying off": "आटवणे सुरू",
    "Dry": "आटलेली",
    "Milking|cow": "दुभती",  # a cow in milk (the badge and quick filter); "Milking" alone is the task, दोहन
    "Pregnant + Milking": "गाभण + दुभती",
    "Milk and pregnancy": "दूध व गाभण स्थिती",
    "{n} days to go": "{n} दिवस बाकी",
    "{n} days past": "{n} दिवस उलटले",
    "{n} day to go": "{n} दिवस बाकी",
    "{n} day past": "{n} दिवस उलटला",
    "{tag}: this reminder was already answered.": "{tag}: या स्मरणपत्राचे उत्तर आधीच दिले आहे.",
    "{tag}: heat observed, so the service of {date} has not taken. A Re-inseminate task for today is waiting for the admin to assign.":
        "{tag}: माज दिसला, म्हणजे {date} चे रेतन यशस्वी झाले नाही. आजचे «पुन्हा रेतन करा» हे काम प्रशासकाने कोणाला तरी देण्याची वाट पाहत आहे.",
    "{tag}: no heat seen. Pregnancy check due on {date}.": "{tag}: माज दिसला नाही. गर्भ तपासणी {date} रोजी करायची आहे.",
    "{tag}: no heat seen. Watch for heat again from {date}.": "{tag}: माज दिसला नाही. {date} पासून पुन्हा माज पाहा.",
    "{tag} is pregnant. Start drying off on {dry}; expected calving {date}.":
        "{tag} गाभण आहे. {dry} रोजी आटवणे सुरू करा; अपेक्षित वेत {date}.",
    "{tag} is not pregnant. Watch for heat from {date}.": "{tag} गाभण नाही. {date} पासून माज पाहा.",
    "{tag}: drying off started.": "{tag}: आटवणे सुरू केले.",
    "{tag}: completely dry. Milking stopped until calving.": "{tag}: पूर्ण आटली. वेतापर्यंत दूध काढणे बंद.",

    # ---------------------------------------------------------------- genetics (cattle register)
    "Genetics": "अनुवंश",
    "Breed purity": "जातीची शुद्धता",
    "Pure": "शुद्ध",
    "Cross": "संकरित",
    "Not known": "माहीत नाही",
    "Cross % (for a cross-bred animal)": "संकर % (संकरित जनावरासाठी)",
    "A2 status": "A2 स्थिती",
    "A2A2": "A2A2",
    "A1A2": "A1A2",
    "A1A1": "A1A1",
    "Not tested": "तपासणी केलेली नाही",
    "tested": "तपासणी",
    "A2 test date": "A2 तपासणीचा दिनांक",
    "A2 test lab": "A2 तपासणी प्रयोगशाळा",
    "INAPH / Pashu Aadhaar no.": "INAPH / पशु आधार क्र.",
    "INAPH / Pashu Aadhaar no. (12 digits)": "INAPH / पशु आधार क्र. (12 अंक)",
    "Registration no.": "नोंदणी क्र.",
    "Cross % must be a number from 0 to 100.": "संकर % हा 0 ते 100 मधील अंक असावा.",
    "The INAPH / Pashu Aadhaar number must be 12 digits.": "INAPH / पशु आधार क्रमांक 12 अंकी असावा.",

    # ---------------------------------------------------------------- Nakshatra cattle (services/nakshatra.py)
    # (the 27 names themselves are in services/nakshatra.py, in English and Marathi)
    "Nakshatra cattle": "नक्षत्र गोवंश",
    "Our speciality: every cow and bull at VrushaA2 is registered under the nakshatra it was born in, "
    "following the Hindu calendar.":
        "आमचे वैशिष्ट्य: वृषाA2 मधील प्रत्येक गाय आणि वळूची नोंद हिंदू पंचांगानुसार त्याच्या जन्मनक्षत्राखाली केली जाते.",
    "Animals in {n} of 27 nakshatras.": "27 पैकी {n} नक्षत्रांमध्ये आमचा गोवंश.",
    "Nakshatra wheel: our active cattle in each of the 27 nakshatras":
        "नक्षत्र चक्र: 27 नक्षत्रांपैकी प्रत्येकातील आमचा सक्रिय गोवंश",
    "Nakshatra wheel: active cattle in each of the 27 nakshatras": "नक्षत्र चक्र: प्रत्येक नक्षत्रातील सक्रिय गोवंश",
    "No animals in this nakshatra yet.": "या नक्षत्रात अजून गोवंश नाही.",
    # how customers get their order: milk delivered home, other products collected at the farm
    "Milk is delivered to your home, morning or evening. Other products: collect them at the farm.":
        "दूध सकाळी किंवा संध्याकाळी घरपोच. इतर उत्पादने फार्मवरून घेऊन जा.",
    "Collect at: {address}.": "येथून घेऊन जा: {address}.",
    "Address and phone on the Contact page": "पत्ता आणि फोन संपर्क पानावर",
    "Fresh from our desi cows. Milk is delivered to your home, morning or evening; other products are collected at the farm.":
        "आमच्या देशी गायींकडून ताजे. दूध सकाळी किंवा संध्याकाळी घरपोच; इतर उत्पादने फार्मवरून घेऊन जायची.",
    "VrushaA2 Dairy Tech Pvt. Ltd.: A2 milk delivered to your home, and ghee and dairy products from desi cows.":
        "वृषाA2 डेरीटेक प्रा. लि.: देशी गायींचे A2 दूध घरपोच, तसेच तूप आणि दुग्धजन्य पदार्थ.",
    "pay when you receive your order": "ऑर्डर मिळाल्यावर पैसे",
    "Delivered to your home, morning or evening.": "सकाळी किंवा संध्याकाळी घरपोच.",
    "Your other products come with the milk.": "तुमची इतर उत्पादने दुधासोबत येतील.",
    "Your details": "तुमचे तपशील",
    "Collect at the farm.": "फार्मवरून घेऊन जा.",
    "The farm gives you the day and time when it approves your order.": "ऑर्डर मंजूर करताना फार्म तुम्हाला दिवस आणि वेळ कळवेल.",
    "Needed when it comes with your milk.": "दुधासोबत हवे असल्यास आवश्यक.",
    "Ticked: it comes with your milk and goes on your monthly milk bill. Not ticked: collect it at the farm and pay when you collect. Phone is required.":
        "खूण केल्यास: दुधासोबत येईल आणि मासिक दूध बिलात जोडले जाईल. खूण न केल्यास: फार्मवरून घेऊन जा आणि घेताना पैसे द्या. फोन आवश्यक आहे.",
    "Pay when you collect. Phone is required.": "घेऊन जाताना पैसे द्या. फोन आवश्यक आहे.",
    "You will collect the order at the farm. The farm gives you the day and time when it approves it.":
        "तुम्ही ऑर्डर फार्मवरून घेऊन जाल. मंजूर करताना फार्म तुम्हाला दिवस आणि वेळ कळवेल.",
    "Collection": "घेऊन जाणे",
    "Collection day": "घेऊन जाण्याचा दिवस",
    "collect at the farm": "फार्मवरून घेऊन जा",
    "Collected": "घेऊन गेले",
    "Mark collected": "घेऊन गेले म्हणून नोंदवा",
    "Total (pay when you collect)": "एकूण (घेऊन जाताना पैसे)",
    "Please enter the collection day to confirm this order.": "ही ऑर्डर मंजूर करण्यासाठी घेऊन जाण्याचा दिवस लिहा.",
    "The collection day cannot be in the past.": "घेऊन जाण्याचा दिवस मागील असू शकत नाही.",
    "Order #{id} approved: collection on {date}.": "ऑर्डर #{id} मंजूर: {date} रोजी घेऊन जायची.",
    # Know your nakshatra (the website's /nakshatra)
    "Know your nakshatra": "तुमचे नक्षत्र जाणून घ्या",
    "Give your birth date, time and place to find your birth nakshatra, and meet our cows and bulls born under it.":
        "तुमची जन्मतारीख, वेळ आणि ठिकाण द्या: तुमचे जन्मनक्षत्र कळेल, आणि त्या नक्षत्रात जन्मलेल्या आमच्या गाई-वळूंची "
        "ओळख होईल.",
    "Your nakshatra: {name}": "तुमचे नक्षत्र: {name}",
    "Nakshatra {n} of 27": "27 पैकी {n} वे नक्षत्र",
    "Approximate.": "अंदाजे.",
    "The birth time isn't known, so this is the moon at sunrise ({time}) at {place}.":
        "जन्मवेळ माहीत नसल्याने हे {place} येथे सूर्योदयाच्या वेळचे ({time}) चंद्राचे नक्षत्र आहे.",
    "That day the moon changed nakshatra: {changes}.": "त्या दिवशी चंद्राचे नक्षत्र बदलले: {changes}.",
    "The moon at {time} at {place}.": "{place} येथे {time} वाजता चंद्राचे नक्षत्र.",
    "until {time}, then {name}": "{time} पर्यंत, नंतर {name}",
    "The moon entered {name} at {time}, close to this time. If you are not sure of the birth time, it may be the "
    "nakshatra before or after.": "चंद्राने {time} वाजता {name} नक्षत्रात प्रवेश केला, या वेळेच्या अगदी जवळ. "
                                  "जन्मवेळ नक्की माहीत नसेल, तर आधीचे किंवा नंतरचे नक्षत्र असू शकते.",
    "Our cattle of {name}": "{name} नक्षत्रातील आमचा गोवंश",
    "DD/MM/YYYY": "दिवस/महिना/वर्ष",
    "As on the birth record, in local time.": "जन्माच्या नोंदीप्रमाणे, स्थानिक वेळ.",
    "I don't know the time": "मला वेळ माहीत नाही",
    "Birth place": "जन्मठिकाण",
    "Place not in the list": "ठिकाण यादीत नाही",
    "Latitude": "अक्षांश",
    "Longitude": "रेखांश",
    "Time zone": "वेळ क्षेत्र",
    "Degrees, north positive. Sangli: 16.85": "अंशांत, उत्तरेला धन. सांगली: 16.85",
    "Degrees, east positive. Sangli: 74.58": "अंशांत, पूर्वेला धन. सांगली: 74.58",
    "A name such as Europe/London, or an offset such as +05:30.": "Europe/London सारखे नाव, किंवा +05:30 सारखा फरक.",
    "We don't save your birth details.": "आम्ही तुमचे जन्मतपशील जतन करत नाही.",
    "They are used only to work out your nakshatra on this page.": "ते फक्त या पानावर तुमचे नक्षत्र काढण्यासाठी वापरले जातात.",
    "Find my nakshatra": "माझे नक्षत्र शोधा",
    "Places:": "ठिकाणे:",
    "Or choose a nakshatra": "किंवा नक्षत्र निवडा",
    "Village not in the list? Choose the nearest town.": "गाव यादीत नाही? जवळचे शहर निवडा.",
    "Within India this doesn't change the nakshatra.": "भारतात यामुळे नक्षत्र बदलत नाही.",
    "Give the birth date.": "जन्मतारीख द्या.",
    "Write the date as DD/MM/YYYY, for example 15/06/1990.": "तारीख दिवस/महिना/वर्ष अशी लिहा, उदा. 15/06/1990.",
    "The date must be from 1 January 1900.": "तारीख 1 जानेवारी 1900 किंवा त्यानंतरची हवी.",
    "Give the birth time, or tick “I don't know the time”.": "जन्मवेळ द्या, किंवा “मला वेळ माहीत नाही” वर खूण करा.",
    "Write the time as 10:30 AM or 22:30.": "वेळ सकाळी 10:30 किंवा 22:30 अशी लिहा.",
    "Give one time, not a range.": "एकच वेळ द्या, वेळेचा पल्ला नको.",
    "Give the latitude.": "अक्षांश द्या.",
    "Give the longitude.": "रेखांश द्या.",
    "Give the time zone.": "वेळ क्षेत्र द्या.",
    "Latitude is a number from -90 to 90, for example 16.85.": "अक्षांश -90 ते 90 मधील संख्या हवी, उदा. 16.85.",
    "Longitude is a number from -180 to 180, for example 74.58.": "रेखांश -180 ते 180 मधील संख्या हवी, उदा. 74.58.",
    "Unknown time zone. Choose one from the list, or write an offset such as +05:30.":
        "हे वेळ क्षेत्र माहीत नाही. यादीतून निवडा, किंवा +05:30 सारखा फरक लिहा.",
    "Give the birth place.": "जन्मठिकाण द्या.",
    "This place is not in our list.": "हे ठिकाण आमच्या यादीत नाही.",
    "Towns in more than one state have this name. Choose one from the list.":
        "या नावाची शहरे एकापेक्षा जास्त राज्यांत आहेत. यादीतून एक निवडा.",
    "The birth date can't be in the future.": "जन्मतारीख भविष्यातील असू शकत नाही.",
    "This time is still to come today.": "ही वेळ आज अजून यायची आहे.",
    "The sun doesn't rise there on that day. Give the birth time.": "त्या दिवशी तिथे सूर्योदय होत नाही. जन्मवेळ द्या.",
    "Calculated from birth date, change if needed.": "जन्मतारखेवरून काढले आहे, गरज असल्यास बदला.",
    "Left blank, it is worked out from the date of birth.": "रिकामे ठेवल्यास जन्मतारखेवरून काढले जाते.",
    "Choose a nakshatra from the list.": "यादीतून नक्षत्र निवडा.",
    "All active animals of this nakshatra": "या नक्षत्राची सर्व सक्रिय जनावरे",
    "Choose a nakshatra to open the register filtered to it.": "त्या नक्षत्राची जनावरे नोंदवहीत पाहण्यासाठी नक्षत्र निवडा.",
    "{n} active animals without a nakshatra": "नक्षत्र नोंदलेले नसलेली {n} सक्रिय जनावरे",
    "{n} active animal without a nakshatra": "नक्षत्र नोंदलेले नसलेले {n} सक्रिय जनावर",
    "See it on the website": "वेबसाइटवर पाहा",
    "{n} cow": "{n} गाय",
    "{n} cows": "{n} गाई",
    "{n} buffalo": "{n} म्हैस",
    "{n} buffaloes": "{n} म्हशी",
    "{n} bull": "{n} वळू",
    "{n} bulls": "{n} वळू",
    "No animals": "गोवंश नाही",
    "{col}: {value} is not one of the 27 nakshatras.": "{col}: {value} हे 27 नक्षत्रांपैकी एक नाही.",
    "One of the 27 nakshatras, in English or Marathi, for example {example}.":
        "27 नक्षत्रांपैकी एक, इंग्रजी किंवा मराठीत, उदा. {example}.",
    "Blank: worked out from the date of birth.": "रिकामे: जन्मतारखेवरून काढले जाते.",

    # ---------------------------------------------------------------- milk subscriptions (services/milk.py)
    # menu and page titles
    "Milk delivery": "दूध वितरण",
    "Delivery list": "वितरण यादी",
    "Mark deliveries": "वितरण नोंदवा",
    "Milk requests": "दुधाच्या विनंत्या",
    "Milk complaints": "दुधाच्या तक्रारी",
    "Milk subscriptions": "दूध सदस्यता",
    "Monthly bills": "मासिक बिले",
    "Milk prices": "दुधाचे दर",
    "My milk": "माझे दूध",
    "My bill": "माझे बिल",
    "Milk bill": "दुधाचे बिल",
    "New subscription": "नवीन सदस्यता",
    "Subscription": "सदस्यता",
    "waiting for an answer": "उत्तराच्या प्रतीक्षेत",
    "Milk for tomorrow": "उद्याचे दूध",
    "{n} to answer": "{n} उत्तर द्यायचे",
    "{amount} unpaid": "{amount} बाकी",
    "Order products": "उत्पादने मागवा",
    # frequencies, weekdays, statuses (stored in English, shown translated)
    "Daily": "रोज",
    "Every 2 days": "दर 2 दिवसांनी",
    "Every 3 days": "दर 3 दिवसांनी",
    "Chosen weekdays": "निवडलेल्या वारी",
    "Mon": "सोम",
    "Tue": "मंगळ",
    "Wed": "बुध",
    "Thu": "गुरु",
    "Fri": "शुक्र",
    "Sat": "शनि",
    "Sun|day": "रवि",
    "Paused": "थांबवलेले",
    "Stopped": "बंद",
    "Less": "कमी",
    "Skip": "नको",
    "Extra": "जास्त",
    "One-time": "एकदाच",
    "Less milk": "कमी दूध",
    "Extra milk": "जास्त दूध",
    "One-time order": "एकदाच ऑर्डर",
    "Accepted": "स्वीकारले",
    "Declined": "नाकारले",
    "Rejected": "नामंजूर",
    "Not delivered": "पोहोचवले नाही",
    "Planned (not marked)": "नियोजित (नोंद केलेली नाही)",
    "Marked by staff": "कर्मचाऱ्याने नोंदवले",
    "Set by complaint": "तक्रारीनुसार बदलले",
    "Cash": "रोख",
    "UPI": "UPI",
    "Bank": "बँक",
    "Regular": "नेहमीचे",
    "Not a delivery day": "वितरणाचा दिवस नाही",
    "Not started yet": "अजून सुरू झाले नाही",
    "Request pending: regular for now": "विनंती प्रलंबित: सध्या नेहमीचे",
    "Request rejected: regular": "विनंती नामंजूर: नेहमीचे",
    "Not answered before delivery": "वितरणापूर्वी उत्तर दिले नाही",
    "8:30 PM": "रात्री 8:30",
    "Under review": "तपासणी सुरू",
    # the customer's My milk page
    "Tomorrow's milk": "उद्याचे दूध",
    "Tomorrow": "उद्या",
    "Your request: {qty} L": "तुमची विनंती: {qty} लि.",
    "Farm": "फार्म",
    "Declined: your regular milk applies.": "नाकारली: तुमचे नेहमीचे दूध येईल.",
    "Declined: no milk that day.": "नाकारली: त्या दिवशी दूध नाही.",
    "No delivery tomorrow.": "उद्या वितरण नाही.",
    "Litres tomorrow": "उद्या किती लिटर",
    "Skip tomorrow": "उद्या दूध नको",
    "Back to regular": "नेहमीप्रमाणे",
    "Less or skip is accepted at once. More milk, or milk on a day without delivery, waits for the farm to accept it.":
        "कमी दूध किंवा दूध नको हे लगेच स्वीकारले जाते. जास्त दूध, किंवा वितरण नसलेल्या दिवशी दूध, फार्मने स्वीकारल्यावरच मिळते.",
    "Changes for tomorrow until {time}.": "उद्याचे बदल {time} पर्यंत करता येतात.",
    "Changes for tomorrow closed at {time}. You can change the day after tomorrow from midnight.":
        "उद्याचे बदल {time} ला बंद झाले. परवाचे बदल मध्यरात्रीनंतर करता येतील.",
    "Start a milk subscription": "दूध सदस्यता सुरू करा",
    "Add another kind of milk": "आणखी एका प्रकारचे दूध जोडा",
    "Milk comes on your delivery days and you pay one bill a month for what was delivered.":
        "तुमच्या वितरणाच्या दिवशी दूध येते आणि जेवढे पोहोचले तेवढ्याचे महिन्यातून एकदा बिल भरायचे.",
    "First delivery day": "पहिला वितरण दिवस",
    "First delivery day: {date}.": "पहिला वितरण दिवस: {date}.",
    "Last delivery day: {date}.": "शेवटचा वितरण दिवस: {date}.",
    "Start subscription": "सदस्यता सुरू करा",
    "Milk subscriptions are not available yet.": "दूध सदस्यता अजून उपलब्ध नाही.",
    "Milk not received?": "दूध मिळाले नाही?",
    "Day": "दिवस",
    "Litres received (0 if none)": "मिळालेले लिटर (काहीच नाही तर 0)",
    "Report": "कळवा",
    "You can report today and the 3 days before. The day stays on your bill, marked Under review, until the farm answers.":
        "आजचा आणि आधीच्या 3 दिवसांचा दिवस कळवता येतो. फार्म उत्तर देईपर्यंत तो दिवस बिलात «तपासणी सुरू» म्हणून राहतो.",
    "No milk in the last 3 days to report.": "गेल्या 3 दिवसांत कळवण्यासारखे दूध नाही.",
    "Received": "मिळाले",
    "Farm remark": "फार्मचा शेरा",
    "Withdraw": "मागे घ्या",
    "Litres each delivery": "प्रत्येक वेळी लिटर",
    "How often": "किती वेळा",
    "Weekdays (only for chosen weekdays)": "वार (फक्त निवडलेल्या वारींसाठी)",
    "Delivery time": "वितरणाची वेळ",
    "until {date}": "{date} पर्यंत",
    "until resumed": "पुन्हा सुरू करेपर्यंत",
    "Starts {date}": "{date} पासून सुरू",
    "last day {date}": "शेवटचा दिवस {date}",
    "From {date}": "{date} पासून",
    "Remove pause": "विराम काढा",
    "Resume from {date}": "{date} पासून पुन्हा सुरू करा",
    "Change litres or how often": "लिटर किंवा वारंवारता बदला",
    "Save change": "बदल जतन करा",
    "Days before stay as they were.": "आधीचे दिवस आहेत तसेच राहतील.",
    "Delivery time and address": "वितरणाची वेळ आणि पत्ता",
    "Pause when away": "बाहेरगावी असताना थांबवा",
    "First day away": "बाहेर असण्याचा पहिला दिवस",
    "Last day away": "बाहेर असण्याचा शेवटचा दिवस",
    "Pause": "थांबवा",
    "Leave the last day blank to pause until resumed.": "पुन्हा सुरू करेपर्यंत थांबवण्यासाठी शेवटचा दिवस रिकामा ठेवा.",
    "Stop the milk": "दूध बंद करा",
    "No milk from": "या दिवसापासून दूध नको",
    "Your bills and payments are kept.": "तुमची बिले आणि भरणा जपून ठेवले जातात.",
    # messages after an action
    "Litres must be in steps of half a litre, like 0.5, 1 or 1.5.": "लिटर अर्ध्या लिटरच्या पटीत असावे, उदा. 0.5, 1 किंवा 1.5.",
    "Choose how often the milk comes.": "दूध किती वेळा यावे ते निवडा.",
    "Choose at least one weekday.": "किमान एक वार निवडा.",
    "Choose the milk.": "दूध निवडा.",
    "The start date must be {date} or later.": "सुरुवातीची तारीख {date} किंवा नंतरची असावी.",
    "Choose morning or evening delivery.": "सकाळ किंवा संध्याकाळ वितरण निवडा.",
    "Please enter the delivery address.": "कृपया वितरणाचा पत्ता भरा.",
    "There is already a subscription for {milk}: change that one instead.": "{milk} साठी आधीच सदस्यता आहे: तीच बदला.",
    "Subscription saved. Your milk starts on {date}.": "सदस्यता जतन झाली. तुमचे दूध {date} पासून सुरू होईल.",
    "Subscription saved.": "सदस्यता जतन झाली.",
    "There is no delivery tomorrow: the subscription is paused, stopped or not started yet.":
        "उद्या वितरण नाही: सदस्यता थांबवलेली, बंद किंवा अजून सुरू झालेली नाही.",
    "Tomorrow: your regular milk.": "उद्या: तुमचे नेहमीचे दूध.",
    "No milk tomorrow.": "उद्या दूध नाही.",
    "Done: {qty} L tomorrow.": "झाले: उद्या {qty} लि.",
    "Asked for {qty} L tomorrow. The farm will accept or decline it; until then your regular milk applies.":
        "उद्यासाठी {qty} लि. मागितले. फार्म ते स्वीकारेल किंवा नाकारेल; तोपर्यंत तुमचे नेहमीचे दूध लागू आहे.",
    "You can report a day from {first} to today.": "{first} पासून आजपर्यंतचा दिवस कळवता येतो.",
    "No milk was due on {date}, so there is nothing to report.": "{date} रोजी दूध येणार नव्हते, त्यामुळे कळवण्यासारखे काही नाही.",
    "Enter the litres you did receive: less than the {qty} L on your bill (0 if none came).":
        "प्रत्यक्ष मिळालेले लिटर भरा: बिलातील {qty} लि. पेक्षा कमी (काहीच आले नाही तर 0).",
    "The farm has already answered your report for {date}.": "{date} च्या तक्रारीला फार्मने आधीच उत्तर दिले आहे.",
    "Thank you. The farm will look at {date}; until then the day stays on your bill, marked Under review.":
        "धन्यवाद. फार्म {date} ची तपासणी करेल; तोपर्यंत तो दिवस बिलात «तपासणी सुरू» म्हणून राहील.",
    "Report withdrawn.": "तक्रार मागे घेतली.",
    "The change can start on {date} or later.": "बदल {date} किंवा नंतर सुरू होऊ शकतो.",
    "This subscription stops before that date.": "ही सदस्यता त्या तारखेपूर्वीच बंद होते.",
    "From {date}: {qty} L, {how}.": "{date} पासून: {qty} लि., {how}.",
    "Delivery details saved.": "वितरणाचे तपशील जतन झाले.",
    "The pause can start on {date} or later.": "विराम {date} किंवा नंतर सुरू होऊ शकतो.",
    "Choose the last day you are away.": "बाहेर असण्याचा शेवटचा दिवस निवडा.",
    "The last day cannot be before the first.": "शेवटचा दिवस पहिल्या दिवसाच्या आधी असू शकत नाही.",
    "Paused from {start} to {end}.": "{start} ते {end} थांबवले.",
    "Paused from {start} until resumed.": "{start} पासून पुन्हा सुरू करेपर्यंत थांबवले.",
    "Milk again from {date}.": "{date} पासून पुन्हा दूध.",
    "The milk can stop from {date} or later.": "दूध {date} किंवा नंतरपासून बंद करता येते.",
    "The milk stops from {date}.": "{date} पासून दूध बंद.",
    "{name} has milk subscription and billing records, so the account is kept. Untick 'Account active' to stop them logging in.":
        "{name} यांच्या दूध सदस्यतेच्या आणि बिलांच्या नोंदी आहेत, म्हणून खाते ठेवले आहे. लॉग इन थांबवण्यासाठी «खाते सक्रिय» वरील खूण काढा.",
    # the bill
    "Download PDF": "PDF डाउनलोड करा",
    "Show": "दाखवा",
    "Period": "कालावधी",
    "Previous balance": "मागील बाकी",
    "Milk this month": "या महिन्याचे दूध",
    "Products this month": "या महिन्याची उत्पादने",
    "Paid this month": "या महिन्यात भरले",
    "Balance due": "भरायची बाकी",
    "Some days have no milk price yet, so they show no amount. The farm will add it.":
        "काही दिवसांचा दुधाचा दर अजून ठरलेला नाही, म्हणून त्यांची रक्कम दिसत नाही. फार्म तो भरेल.",
    "Milk, day by day": "दूध, दिवसानुसार",
    "Rate": "दर",
    "Amount": "रक्कम",
    "Note": "टीप",
    "Complaint approved": "तक्रार मंजूर",
    "Complaint rejected": "तक्रार नामंजूर",
    "Report a problem": "अडचण कळवा",
    "No milk this month.": "या महिन्यात दूध नाही.",
    "Products delivered with the milk": "दुधासोबत पोहोचवलेली उत्पादने",
    "Payments this month": "या महिन्यातील भरणा",
    "Mode": "प्रकार",
    "Delete payment": "भरणा हटवा",
    "No payments recorded this month.": "या महिन्यात भरणा नोंदलेला नाही.",
    "Date received": "मिळाल्याची तारीख",
    "Amount (₹)": "रक्कम (₹)",
    "Record payment": "भरणा नोंदवा",
    "Record a payment": "भरणा नोंदवा",
    "Litres / qty": "लिटर / प्रमाण",
    # the cart and orders
    "Deliver with my milk and add to my monthly bill": "माझ्या दुधासोबत पोहोचवा आणि मासिक बिलात जोडा",
    "It comes with your milk and is added to your monthly milk bill.": "ती तुमच्या दुधासोबत येईल आणि मासिक दूध बिलात जोडली जाईल.",
    "Total (on the monthly milk bill)": "एकूण (मासिक दूध बिलात)",
    # the delivery list and marking deliveries
    "Totals": "एकूण",
    "No milk to deliver on this day.": "या दिवशी पोहोचवायचे दूध नाही.",
    "Change": "बदल",
    "Also bring": "सोबत न्या",
    "New customer": "नवीन ग्राहक",
    "New quantity from today": "आजपासून नवीन प्रमाण",
    "No milk today for": "आज दूध नाही",
    "Slot": "वेळ",
    "Why": "कारण",
    "Products only (no milk that day)": "फक्त उत्पादने (त्या दिवशी दूध नाही)",
    "Only change what was different: a customer not delivered to, or a different quantity. Deliveries not marked are billed as planned.":
        "फक्त जे वेगळे झाले ते बदला: ज्या ग्राहकाला दूध पोहोचले नाही, किंवा वेगळे प्रमाण. नोंद न केलेल्या वितरणाचे बिल नियोजनाप्रमाणे होते.",
    "Planned": "नियोजित",
    "Delivered?": "पोहोचवले?",
    "Recorded": "नोंद",
    "Delivered to {name}?": "{name} यांना पोहोचवले?",
    "Litres for {name}": "{name} यांचे लिटर",
    "Not marked: billed as planned": "नोंद नाही: नियोजनाप्रमाणे बिल",
    "Save changes": "बदल जतन करा",
    "No milk was planned on this day.": "या दिवशी दूध नियोजित नव्हते.",
    "Deliveries can be marked for today or earlier.": "आजचे किंवा आधीचेच वितरण नोंदवता येते.",
    "Not saved for {names}: litres must be in steps of half a litre.": "{names} साठी जतन झाले नाही: लिटर अर्ध्या लिटरच्या पटीत असावे.",
    "Saved {n} changes for {date}. Deliveries not marked are billed as planned.":
        "{date} चे {n} बदल जतन झाले. नोंद न केलेल्या वितरणाचे बिल नियोजनाप्रमाणे होते.",
    # the admin: prices, requests, complaints, subscriptions, bills
    "per litre today": "आजचा प्रति लिटर दर",
    "New price": "नवीन दर",
    "Price per litre (₹)": "प्रति लिटर दर (₹)",
    "Applies from": "पासून लागू",
    "Save price": "दर जतन करा",
    "A date in the past bills the deliveries from that date again at this price.":
        "मागील तारीख दिल्यास त्या तारखेपासूनच्या वितरणाचे बिल या दराने पुन्हा केले जाते.",
    "Add your milk (Cow A2, Buffalo...) first.": "आधी तुमचे दूध (गाय A2, म्हैस...) जोडा.",
    # the milk form (Milk > Settings): one milk, its one price, no stock
    "Add milk": "दूध जोडा",
    "Cow A2 milk": "गाय A2 दूध",
    "Short description": "थोडक्यात माहिती",
    "Available": "उपलब्ध",
    "Not available: hidden from the shop and from new subscriptions. Running subscriptions continue.":
        "उपलब्ध नसल्यास: दुकानात आणि नवीन सदस्यतेसाठी दिसत नाही. चालू सदस्यता सुरू राहतात.",
    "Applies from today.": "आजपासून लागू.",
    "Applies from today. Days before today keep their price.":
        "आजपासून लागू. आजच्या आधीच्या दिवसांचा दर तोच राहतो.",
    "Please enter the name of the milk.": "कृपया दुधाचे नाव लिहा.",
    "Keep the name to {n} characters or fewer.": "नाव जास्तीत जास्त {n} अक्षरांचे ठेवा.",
    "There is already a milk with this name.": "या नावाचे दूध आधीच आहे.",
    "Keep the description to {n} characters or fewer.": "माहिती जास्तीत जास्त {n} अक्षरांची ठेवा.",
    "{milk} added: {price} per litre from today.": "{milk} जोडले: आजपासून प्रति लिटर {price}.",
    "{milk} saved: {price} per litre from today. Days before today keep their price.":
        "{milk} जतन केले: आजपासून प्रति लिटर {price}. आजच्या आधीच्या दिवसांचा दर तोच राहतो.",
    "{milk} saved.": "{milk} जतन केले.",
    "Not needed": "गरज नाही",
    "Milk is added and changed in Milk > Settings.": "दूध «दूध > सेटिंग्ज» मध्ये जोडले व बदलले जाते.",
    # order milk once (the shop and the cart), and the staff limits on products and orders
    "Order once": "एकदाच ऑर्डर करा",
    "Litres of {product}": "{product} किती लिटर",
    "Added {qty} L of {product} to your cart.": "{qty} लिटर {product} कार्टमध्ये टाकले.",
    "Choose 0.5 to 50 litres, in steps of half a litre.": "0.5 ते 50 लिटर निवडा, अर्ध्या लिटरच्या टप्प्याने.",
    "At most {n} L of each milk per order: your cart already has {c} L.":
        "एका ऑर्डरमध्ये प्रत्येक दूध जास्तीत जास्त {n} लिटर: तुमच्या कार्टमध्ये आधीच {c} लिटर आहे.",
    "Milk day": "दुधाचा दिवस",
    "From {date}. Orders for tomorrow close at {time}.": "{date} पासून. उद्याच्या ऑर्डर {time} ला बंद होतात.",
    "Morning or evening": "सकाळ की संध्याकाळ",
    "Choose the day for your milk.": "दुधाचा दिवस निवडा.",
    "Milk for tomorrow can be ordered until {time}. Choose a later day.":
        "उद्याचे दूध {time} पर्यंत ऑर्डर करता येते. नंतरचा दिवस निवडा.",
    "Choose a day from {date}.": "{date} पासूनचा दिवस निवडा.",
    "Milk can be ordered at most {n} days ahead.": "दूध जास्तीत जास्त {n} दिवस आधी ऑर्डर करता येते.",
    "Choose Morning or Evening.": "सकाळ किंवा संध्याकाळ निवडा.",
    "Cannot be ordered now": "आता ऑर्डर करता येत नाही",
    "{product} cannot be ordered now ({why}). Remove it from your cart to order the rest.":
        "{product} आता ऑर्डर करता येत नाही ({why}). बाकीचे ऑर्डर करण्यासाठी ते कार्टमधून काढा.",
    "{product} cannot be ordered now.": "{product} आता ऑर्डर करता येत नाही.",
    "The price of {product} is now {price}.": "{product} ची किंमत आता {price} आहे.",
    "Order #{id} is already placed.": "ऑर्डर #{id} आधीच दिली आहे.",
    "An order was placed since this page was opened. Check your cart and press Place order again.":
        "हे पान उघडल्यानंतर एक ऑर्डर दिली गेली. कार्ट तपासा आणि पुन्हा «ऑर्डर द्या» दाबा.",
    "Milk on {date}, {slot}. The order waits for the farm's approval.":
        "दूध {date}, {slot}. ऑर्डर फार्मच्या मंजुरीची वाट पाहत आहे.",
    "The order waits for the farm to approve it.": "ऑर्डर फार्मने मंजूर करेपर्यंत थांबते.",
    "Delivery": "वितरण",
    "Collect from the farm": "फार्मवरून घेऊन जाणे",
    "Mark delivered": "दिले म्हणून नोंदवा",
    "Only the admin can change prices.": "किंमत फक्त ॲडमिन बदलू शकतात.",
    # the admin's answer to orders (Customer orders, the order page) and one-time milk on Milk > Today
    "Extra day": "जादा दिवस",
    "Home delivery": "घरपोच",
    "Farm pickup": "फार्मवरून घेणे",
    "One time": "एकदाच",
    "One-time milk": "एकदाच मागवलेले दूध",
    "Your answer": "तुमचे उत्तर",
    "Approve order #{id}": "ऑर्डर #{id} मंजूर करा",
    "Reject order #{id}": "ऑर्डर #{id} नाकारा",
    "Reason for rejecting": "नाकारण्याचे कारण",
    "Milk not available that day": "त्या दिवशी दूध उपलब्ध नाही",
    "Collect from": "घेण्याची वेळ: पासून",
    "Collect until": "घेण्याची वेळ: पर्यंत",
    "Collection time": "घेण्याची वेळ",
    "Message to the customer (optional)": "ग्राहकासाठी संदेश (ऐच्छिक)",
    "Please collect the milk from the farm between 6:00 and 8:00 AM": "कृपया सकाळी 6:00 ते 8:00 दरम्यान फार्मवरून दूध घेऊन जा",
    "Enter the collection time: from when.": "घेण्याची वेळ लिहा: केव्हापासून.",
    "Enter the collection time: until when.": "घेण्याची वेळ लिहा: केव्हापर्यंत.",
    "The collection time must end after it starts.": "घेण्याची वेळ सुरू झाल्यानंतरच संपली पाहिजे.",
    "Keep the message to {n} characters or fewer.": "संदेश जास्तीत जास्त {n} अक्षरांचा ठेवा.",
    "Write the reason for rejecting the order.": "ऑर्डर नाकारण्याचे कारण लिहा.",
    "Keep the reason to {n} characters or fewer.": "कारण जास्तीत जास्त {n} अक्षरांचे ठेवा.",
    "Order #{id} was already answered: {status}. Nothing was changed.":
        "ऑर्डर #{id} ला आधीच उत्तर दिले आहे: {status}. काहीही बदलले नाही.",
    "Approve order #{id} before it is delivered.": "ऑर्डर #{id} देण्याआधी ती मंजूर करा.",
    "Order #{id} rejected: {reason}": "ऑर्डर #{id} नाकारली: {reason}",
    "Order #{id} approved: delivery unavailable.": "ऑर्डर #{id} मंजूर: वितरण उपलब्ध नाही.",
    "Order #{id} approved: expected delivery {date}.": "ऑर्डर #{id} मंजूर: अपेक्षित वितरण {date}.",
    "Order #{id} approved: milk on {date}, {slot}.": "ऑर्डर #{id} मंजूर: दूध {date}, {slot}.",
    "Collection from the farm: {start} to {end}.": "फार्मवरून घेण्याची वेळ: {start} ते {end}.",
    "Order #{id} delivered.": "ऑर्डर #{id} दिली.",
    # approval of milk subscriptions and of requests for more milk
    "A request for {milk} is already waiting for the farm's answer.": "{milk} ची विनंती आधीच फार्मच्या उत्तराची वाट पाहत आहे.",
    "Ask again": "पुन्हा विचारा",
    "Asked for {qty} L, {how}, from {date}. The farm will approve or reject it; until then your plan stays as it is.":
        "{date} पासून {qty} लिटर, {how} मागितले. फार्म ते मंजूर किंवा नामंजूर करेल; तोपर्यंत तुमची योजना आहे तशीच राहते.",
    "Asks for {terms}, {slot}, from {date}": "{date} पासून {terms}, {slot} मागते",
    "It replaces your earlier request for more milk.": "हे तुमच्या आधीच्या जादा दुधाच्या विनंतीची जागा घेते.",
    "Less milk is changed at once. More milk is a request: the farm approves it first, and until then your plan stays as it is.":
        "कमी दूध लगेच बदलते. जादा दूध ही विनंती आहे: फार्म आधी ती मंजूर करते, तोपर्यंत तुमची योजना आहे तशीच राहते.",
    "More milk": "जादा दूध",
    "More milk approved: {qty} L, {how}, from {date}.": "जादा दूध मंजूर: {date} पासून {qty} लिटर, {how}.",
    "More milk asked: {terms} from {date}": "जादा दूध मागितले: {date} पासून {terms}",
    "No milk is delivered or billed before the farm approves it.": "फार्मने मंजूर करेपर्यंत दूध दिले जात नाही आणि बिलही होत नाही.",
    "Now {old}; asks for {new} from {date}": "आता {old}; {date} पासून {new} मागते",
    "The farm approves a new subscription first. No milk is delivered or billed before that.":
        "नवीन सदस्यता फार्म आधी मंजूर करते. त्याआधी दूध दिले जात नाही आणि बिलही होत नाही.",
    "The first day cannot be in the past.": "पहिला दिवस मागील तारखेचा असू शकत नाही.",
    "The plan has stopped: the request can only be rejected.": "योजना थांबली आहे: विनंती फक्त नामंजूर करता येते.",
    "The plan was changed after the request: it can only be rejected.": "विनंतीनंतर योजना बदलली: ती फक्त नामंजूर करता येते.",
    "The plan was paused after the request: it can only be rejected.": "विनंतीनंतर योजना थांबवली गेली: ती फक्त नामंजूर करता येते.",
    "The request for more milk was rejected.": "जादा दुधाची विनंती नामंजूर केली.",
    "This request was already answered.": "या विनंतीला आधीच उत्तर दिले आहे.",
    "This request was already answered: {answer}. Nothing was changed.": "या विनंतीला आधीच उत्तर दिले आहे: {answer}. काहीही बदलले नाही.",
    "This request was withdrawn by the customer.": "ग्राहकाने ही विनंती मागे घेतली.",
    "Withdraw this request?": "ही विनंती मागे घ्यायची?",
    "Write the reason for rejecting the request.": "विनंती नामंजूर करण्याचे कारण लिहा.",
    "Your request for more milk was withdrawn.": "तुमची जादा दुधाची विनंती मागे घेतली.",
    "Your request for {milk} from {date} is waiting for the farm's approval. No milk is delivered or billed before that.":
        "{date} पासून {milk} साठी तुमची विनंती फार्मच्या मंजुरीची वाट पाहत आहे. त्याआधी दूध दिले जात नाही आणि बिलही होत नाही.",
    "Your request was withdrawn.": "तुमची विनंती मागे घेतली.",
    "Your requests": "तुमच्या विनंत्या",
    "from {date}": "{date} पासून",
    "{name} already has a running subscription for this milk: reject this request.":
        "{name} यांचे या दुधाची सदस्यता आधीच चालू आहे: ही विनंती नामंजूर करा.",
    "{name}: the subscription is approved. The milk starts on {date}.": "{name}: सदस्यता मंजूर. दूध {date} पासून सुरू.",
    "Not enough stock to restore order #{id}: {products}. Nothing was changed.":
        "ऑर्डर #{id} पुन्हा सुरू करण्यासाठी पुरेसा साठा नाही: {products}. काहीही बदलले नाही.",
    "Show all orders": "सर्व ऑर्डर दाखवा",
    "Subscribe": "सदस्यता घ्या",
    "{n} shown here.": "इथे {n} दाखवल्या.",
    "{n} order waits for approval in all.": "एकूण {n} ऑर्डर मंजुरीच्या प्रतीक्षेत आहे.",
    "{n} orders wait for approval in all.": "एकूण {n} ऑर्डर मंजुरीच्या प्रतीक्षेत आहेत.",
    "{name}: the subscription request was rejected.": "{name}: सदस्यतेची विनंती नामंजूर केली.",
    "Price history": "दरांचा इतिहास",
    "Per litre": "प्रति लिटर",
    "Set by": "ठरवणारे",
    "Delete price": "दर हटवा",
    "Current password is wrong.": "सध्याचा पासवर्ड चुकीचा आहे.",
    "Nothing was saved: please correct the fields marked below.": "काहीही जतन झाले नाही: खाली खूण केलेल्या जागा दुरुस्त करा.",
    "Delete the price of {price} per litre from {date}? Deliveries from that date are billed at the price before it.":
        "{date} पासूनचा प्रति लिटर {price} दर हटवायचा? त्या दिवसापासूनच्या वितरणाला आधीचा दर लागेल.",
    "Delete the payment of {amount} on {date}? The balance due goes up by {amount}.":
        "{date} चा {amount} भरणा हटवायचा? भरायची बाकी {amount} ने वाढेल.",
    "Stop the milk from {from}? The last delivery day is {last}. Bills and payments are kept.":
        "{from} पासून दूध बंद करायचे? शेवटचा वितरण दिवस: {last}. बिले आणि भरणा जपून ठेवले जातात.",
    "No prices yet.": "अजून दर नाहीत.",
    "Enter the price per litre, like 90 or 92.50.": "प्रति लिटर दर भरा, उदा. 90 किंवा 92.50.",
    "Choose the date the price applies from.": "दर कोणत्या तारखेपासून लागू आहे ते निवडा.",
    "Price saved: {price} per litre from {date}.": "दर जतन झाला: {date} पासून प्रति लिटर {price}.",
    "Deliveries from {date} have been billed again at the new price.": "{date} पासूनच्या वितरणाचे बिल नवीन दराने पुन्हा केले.",
    "Price deleted. Deliveries from {date} use the price before it.": "दर हटवला. {date} पासूनच्या वितरणाला आधीचा दर लागेल.",
    "Accepting all needs": "सर्व स्वीकारल्यास लागेल",
    "Request": "विनंती",
    "Wants": "हवे",
    "Answer": "उत्तर",
    "Remark (optional)": "शेरा (ऐच्छिक)",
    "Decline": "नाकारा",
    "No requests waiting for this day.": "या दिवसासाठी कोणतीही विनंती प्रलंबित नाही.",
    "Answered recently": "अलीकडे उत्तर दिलेल्या",
    "This request has already been answered.": "या विनंतीला आधीच उत्तर दिले आहे.",
    "Approved: {qty} L on {date}.": "मंजूर: {date} रोजी {qty} लि.",
    "Rejected: the regular milk applies on {date}.": "नामंजूर: {date} रोजी नेहमीचे दूध.",
    "Customer says": "ग्राहक म्हणतात",
    "Not recorded yet": "अजून नोंद नाही",
    "Remark for the customer": "ग्राहकासाठी शेरा",
    "Reject": "नामंजूर करा",
    "No complaints.": "तक्रारी नाहीत.",
    "This report has already been answered.": "या तक्रारीला आधीच उत्तर दिले आहे.",
    "Report approved: {date} is now billed at {qty} L.": "तक्रार मंजूर: {date} चे बिल आता {qty} लि. चे.",
    "Report rejected: {date} stays on the bill as recorded.": "तक्रार नामंजूर: {date} नोंदीप्रमाणे बिलात राहील.",
    "Quantity and frequency": "प्रमाण आणि वारंवारता",
    "Area": "भाग",
    "Bill": "बिल",
    "No subscriptions yet.": "अजून सदस्यता नाहीत.",
    "Choose": "निवडा",
    "Choose the customer.": "ग्राहक निवडा.",
    "No customer accounts yet. Customers sign up on the website.": "अजून ग्राहक खाती नाहीत. ग्राहक वेबसाइटवर नोंदणी करतात.",
    "Leave the address blank to use the one on the customer's account.": "ग्राहकाच्या खात्यावरील पत्ता वापरण्यासाठी पत्ता रिकामा ठेवा.",
    "Save subscription": "सदस्यता जतन करा",
    "Recent deliveries": "अलीकडील वितरण",
    "No deliveries yet.": "अजून वितरण नाही.",
    "Paid": "भरले",
    "No milk customers yet.": "अजून दुधाचे ग्राहक नाहीत.",
    "Choose the date the money was received (today or earlier).": "पैसे मिळाल्याची तारीख निवडा (आज किंवा आधीची).",
    "Enter the amount received, like 1500 or 1499.50.": "मिळालेली रक्कम भरा, उदा. 1500 किंवा 1499.50.",
    "Choose how it was paid.": "पैसे कसे दिले ते निवडा.",
    "Payment of {amount} recorded.": "{amount} चा भरणा नोंदवला.",
    "Payment deleted.": "भरणा हटवला.",
    # typed text with a fixed meaning (the machine got these wrong: "chhaas" is ताक, curd is "set", not "kept")
    "Masala chhaas": "मसाला ताक",
    "Set overnight in clay pots.": "मातीच्या भांड्यांत रात्रभर लावलेले दही.",
    "This payment was already recorded.": "हा भरणा आधीच नोंदवला आहे.",
    "A payment of {amount} on {date} was already saved from this form. The new values were not saved: check the bill,"
    " then record it again if it is a new payment.":
        "या फॉर्ममधून {date} चा {amount} भरणा आधीच जतन झाला आहे. नवीन माहिती जतन झाली नाही: बिल तपासा, आणि हा"
        " नवीन भरणा असेल तर पुन्हा नोंदवा.",
    # My milk: the subscribe form, the summary line, the month calendar and the day dialog
    "Litres per day": "दररोज लिटर",
    "Half a litre less": "अर्धा लिटर कमी",
    "Half a litre more": "अर्धा लिटर जास्त",
    "{price} / litre": "{price} / लिटर",
    "Price not set yet": "दर अजून ठरलेला नाही",
    "Price not set yet for {milk}. Please choose another milk or ask the farm.":
        "{milk} चा दर अजून ठरलेला नाही. कृपया दुसरे दूध निवडा किंवा फार्मला विचारा.",
    "Prices are not set yet. Please ask the farm.": "दर अजून ठरलेले नाहीत. कृपया फार्मला विचारा.",
    "Choose a milk that has a price on the first delivery day.": "पहिल्या वितरणाच्या दिवशी दर असलेले दूध निवडा.",
    "{qty} L × {price} = {amount} per day, about {month} per month":
        "{qty} लि. × {price} = दररोज {amount}, महिन्याला सुमारे {month}",
    "{qty} L × {price} = {amount} per delivery, about {month} per month":
        "{qty} लि. × {price} = प्रत्येक वितरणाला {amount}, महिन्याला सुमारे {month}",
    "You already get every kind of milk we have.": "आमच्याकडील प्रत्येक प्रकारचे दूध तुम्ही आधीच घेता.",
    "Milk settings": "दुधाची सेटिंग्ज",
    "Settings": "सेटिंग्ज",
    "Your plan": "तुमची योजना",
    "Your milk": "तुमचे दूध",
    "This month so far: {amount}": "या महिन्यात आतापर्यंत: {amount}",
    "Tomorrow: {qty} L": "उद्या: {qty} लि.",
    "{qty} L": "{qty} लि.",
    "Previous month": "मागील महिना",
    "Next month": "पुढील महिना",
    "Loading…": "लोड होत आहे…",
    "The calendar could not be loaded. Check your connection and reload the page.":
        "कॅलेंडर लोड झाले नाही. इंटरनेट तपासा आणि पान पुन्हा उघडा.",
    "The calendar needs JavaScript. You can still change your plan in Settings and see every day on My bill.":
        "कॅलेंडरसाठी JavaScript लागते. तरीही सेटिंग्जमध्ये योजना बदलता येईल आणि माझे बिल मध्ये प्रत्येक दिवस पाहता येईल.",
    "What the colours mean": "रंगांचा अर्थ",
    "{day}, {qty} L, {state}": "{day}, {qty} लि., {state}",
    "Tap a day to change it. Days after tomorrow can be changed any time, tomorrow until {time}. Less milk or a pause is done at once; more milk waits for the farm.":
        "बदलण्यासाठी दिवसावर टॅप करा. परवापासूनचे दिवस कधीही बदलता येतात, उद्याचा दिवस {time} पर्यंत. कमी दूध किंवा विराम लगेच लागू होतो; जास्त दूध फार्मच्या मंजुरीची वाट पाहते.",
    "Changed": "बदललेले",
    "Waiting": "वाट पाहत आहे",
    "No milk": "दूध नाही",
    "This day has passed.": "हा दिवस निघून गेला आहे.",
    "Today's milk is already on its way.": "आजचे दूध आधीच निघाले आहे.",
    "Changes for tomorrow closed at 8:30 PM.": "उद्याचे बदल रात्री 8:30 ला बंद झाले.",
    "Days more than 90 days ahead cannot be changed yet.": "90 दिवसांपेक्षा पुढचे दिवस अजून बदलता येत नाहीत.",
    "Close": "बंद करा",
    "Regular: {qty} L": "नेहमीचे: {qty} लि.",
    "{qty} L × {price} = {amount}": "{qty} लि. × {price} = {amount}",
    "{qty} L · {amount}": "{qty} लि. · {amount}",
    "More than {qty} L waits for the farm to approve it.": "{qty} लि. पेक्षा जास्त दूध फार्मच्या मंजुरीची वाट पाहील.",
    "Not a delivery day: milk on this day waits for the farm to approve it.":
        "हा वितरणाचा दिवस नाही: या दिवशीचे दूध फार्मच्या मंजुरीची वाट पाहील.",
    "You asked for {qty} L: {status}": "तुम्ही {qty} लि. मागितले: {status}",
    "Farm: {remark}": "फार्म: {remark}",
    "Paused {dates}": "थांबवलेले {dates}",
    "You reported {qty} L received: {status}": "तुम्ही {qty} लि. मिळाल्याचे कळवले: {status}",
    "Withdraw report": "तक्रार मागे घ्या",
    "Litres (0 = no milk this day)": "लिटर (0 = या दिवशी दूध नको)",
    "Pause this day": "हा दिवस थांबवा",
    "Pause from this day to": "या दिवसापासून थांबवा, शेवटचा दिवस",
    "Pause these days": "हे दिवस थांबवा",
    "Resume from this day": "या दिवसापासून पुन्हा सुरू करा",
    "Milk not received / received less": "दूध मिळाले नाही / कमी मिळाले",
    "The day stays on your bill, marked Under review, until the farm answers.":
        "फार्म उत्तर देईपर्यंत तो दिवस बिलात «तपासणी सुरू» म्हणून राहील.",
    "There is no delivery on {date}: the subscription is paused, stopped or not started yet.":
        "{date} रोजी वितरण नाही: सदस्यता थांबवलेली, बंद किंवा अजून सुरू झालेली नाही.",
    "{date}: your regular milk.": "{date}: तुमचे नेहमीचे दूध.",
    "No milk on {date}.": "{date} रोजी दूध नाही.",
    "Done: {qty} L on {date}.": "झाले: {date} रोजी {qty} लि.",
    "Asked for {qty} L on {date}. The farm will approve or reject it; until then your regular milk applies.":
        "{date} साठी {qty} लि. मागितले. फार्म ते मंजूर किंवा नामंजूर करेल; तोपर्यंत तुमचे नेहमीचे दूध लागू आहे.",
    "Day-by-day changes from {date} were cleared: set them again on the calendar if you still need them.":
        "{date} पासूनचे दिवसवार बदल काढले: अजून हवे असल्यास कॅलेंडरवर पुन्हा करा.",
    "Choose a day.": "दिवस निवडा.",
    # the farm's Milk page: Today, Customers, Bills, Settings
    "Bills": "बिले",
    "Balance": "बाकी",
    "Tomorrow: {litres} L": "उद्या: {litres} लि.",
    "{n} customers": "{n} ग्राहक",
    "1 customer": "1 ग्राहक",
    "{n} paused": "{n} थांबवलेले",
    "Needs your answer": "तुमच्या उत्तराची वाट",
    "Waiting for an answer: {n}": "उत्तराच्या प्रतीक्षेत: {n}",
    "Wants {qty} L": "{qty} लि. हवे",
    "regular {qty} L": "नेहमी {qty} लि.",
    "Says {got} L came, of {billed} L": "{billed} लि. पैकी {got} लि. मिळाले असे म्हणतात",
    "Which list": "कोणती यादी",
    "Tomorrow morning": "उद्या सकाळ",
    "Tomorrow evening": "उद्या संध्याकाळ",
    "Another day": "दुसरा दिवस",
    "No milk for": "यांना दूध नाही",
    "Not delivered?": "पोहोचवले नाही?",
    "Gave (L)": "दिले (लि.)",
    "Gave {qty} L": "{qty} लि. दिले",
    "As planned": "ठरल्याप्रमाणे",
    "Fixed by an approved report": "मंजूर तक्रारीने ठरलेला दिवस",
    "Delivered is assumed. Note anything not delivered on the day itself, on the Today list.":
        "दूध पोहोचवले असे गृहीत धरले जाते. जे पोहोचवले नाही ते त्याच दिवशी «आज» यादीत नोंदवा.",
    "Order #{id} delivered": "ऑर्डर #{id} पोहोचवली",
    "Order #{id} delivered: it goes on the milk bill.": "ऑर्डर #{id} पोहोचवली: ती दुधाच्या बिलात जाईल.",
    "Order #{id} can't be marked delivered now.": "ऑर्डर #{id} आता पोहोचवली म्हणून नोंदवता येत नाही.",
    "No milk was planned for this customer on {date}.": "{date} रोजी या ग्राहकासाठी दूध ठरलेले नव्हते.",
    "A report the farm approved has fixed this day: only the owner can change it.":
        "फार्मने मंजूर केलेल्या तक्रारीने हा दिवस ठरला आहे: फक्त मालक तो बदलू शकतात.",
    "{name}: not delivered on {date}.": "{name}: {date} रोजी पोहोचवले नाही.",
    "{name}: {qty} L on {date}.": "{name}: {date} रोजी {qty} लि.",
    "{name}: delivered as planned on {date}.": "{name}: {date} रोजी ठरल्याप्रमाणे पोहोचवले.",
    "Name, area or phone": "नाव, भाग किंवा फोन",
    "Nothing matches.": "काहीही जुळत नाही.",
    "Amount: milk and products on the bill this month. Balance: what is still to pay, with earlier months.":
        "रक्कम: या महिन्यातील बिलावरील दूध आणि उत्पादने. बाकी: आधीच्या महिन्यांसह अजून भरायचे.",
    "Today: {price} per litre": "आज: प्रति लिटर {price}",
    "Not for sale": "विक्रीसाठी नाही",

    # ---------------------------------------------------------------- Analytics (the admin: sales and cattle)
    "Analytics": "विश्लेषण",
    "Analytics needs JavaScript to draw its numbers and charts.": "विश्लेषणातील आकडे आणि आलेख दाखवण्यासाठी JavaScript लागते.",
    "7 days": "7 दिवस",
    "30 days": "30 दिवस",
    "This month": "हा महिना",
    "FY": "आर्थिक वर्ष",
    "Year": "वर्ष",
    "Dates": "तारखा",
    "{start} to {end}": "{start} ते {end}",
    "Updated {time}": "{time} वाजता अद्ययावत",
    "Key figures": "मुख्य आकडे",
    "Total sales": "एकूण विक्री",
    "Milk sold": "विकलेले दूध",
    "Outstanding balance": "येणे बाकी",
    "Milk customers": "दूध ग्राहक",
    "Milk produced": "दूध उत्पादन",
    "Herd": "कळप",
    "Milk {m} · Shop {s}": "दूध {m} · दुकान {s}",
    "{x} billed": "बिल {x}",
    "{n} new · {s} stopped": "{n} नवे · {s} बंद",
    "{x} L per cow a day": "प्रति गाय दररोज {x} लि.",
    "+{n} added in this period": "या काळात +{n} नवीन",
    "Milking {m} · Pregnant {p} · Dry {d} · Heifers {h} · Calves {c}":
        "दुभत्या {m} · गाभण {p} · आटलेल्या {d} · कालवडी {h} · वासरे {c}",
    "yesterday: {x}": "काल: {x}",
    "Before ({range}): {x}": "आधी ({range}): {x}",
    "new": "नवीन",
    "no change": "बदल नाही",
    "Needs attention": "लक्ष द्या",
    "All clear: nothing needs attention.": "सर्व ठीक: कशाकडेही लक्ष देण्याची गरज नाही.",
    "Calvings due within 7 days": "7 दिवसांत अपेक्षित वेत",
    "Heat watches due": "माजावर लक्ष ठेवायचे",
    "Open milk complaints": "उघड्या दूध तक्रारी",
    "Pregnancy checks due": "गर्भ तपासणी बाकी",
    "Sick animals (last 14 days)": "आजारी जनावरे (मागील 14 दिवस)",
    "Bills unpaid over 30 days": "30 दिवसांहून जुनी न भरलेली बिले",
    "Sales trend": "विक्रीचा कल",
    "Sales by product": "उत्पादनानुसार विक्री",
    "Herd by stage": "अवस्थेनुसार कळप",
    "Milk produced vs sold": "दूध उत्पादन आणि विक्री",
    "By stage": "अवस्थेनुसार",
    "By breed": "जातीनुसार",
    "Show the herd": "कळप दाखवा",
    "Heifers": "कालवडी",
    "An animal can be in more than one group.": "एक जनावर एकापेक्षा जास्त गटांत असू शकते.",
    "Produced": "उत्पादन",
    "Surplus (produced − sold)": "शिल्लक (उत्पादन − विक्री)",
    "No sales yet": "अजून विक्री नाही",
    "No milk recorded yet": "अजून दुधाची नोंद नाही",
    "No cattle yet": "अजून जनावरे नाहीत",
    "Showing only: {name}": "फक्त: {name}",
    "Choose a product to filter the sales trend and top customers": "विक्रीचा कल आणि मुख्य ग्राहक गाळण्यासाठी उत्पादन निवडा",
    "{n} deliveries have no milk price yet and count as ₹0.": "{n} वितरणांना अजून दुधाचा दर नाही, म्हणून ते ₹0 धरले आहेत.",
    "Top 5 customers": "पहिले 5 ग्राहक",
    "Top 5 cows by milk": "दुधात पहिल्या 5 गायी",
    "The numbers could not be loaded. Check your connection and try again.":
        "आकडे आणता आले नाहीत. इंटरनेट तपासा आणि पुन्हा प्रयत्न करा.",
    "Charts could not load. The numbers above are complete.": "आलेख दिसू शकले नाहीत. वरचे आकडे पूर्ण आहेत.",
    "Choose a start date and an end date.": "सुरुवातीची आणि शेवटची तारीख निवडा.",
    "Sales per period in rupees, milk and shop": "प्रत्येक काळातील रुपयांतील विक्री, दूध आणि दुकान",
    "Share of sales by product": "उत्पादनानुसार विक्रीचा वाटा",
    "Active cattle in each group": "प्रत्येक गटातील सक्रिय जनावरे",
    "Litres of milk produced and sold": "उत्पादित आणि विकलेले दूध (लिटर)",
    "Chart {n} of {total}": "आलेख {n} / {total}",
    # checks before saving (services/checks.py and the forms): shown beside the field
    "Please correct the fields marked below.": "खाली खूण केलेल्या जागा दुरुस्त करा.",
    "The farm app is busy, please try again in a moment.": "फार्म ॲप सध्या व्यस्त आहे, कृपया थोड्या वेळाने पुन्हा प्रयत्न करा.",
    "Some values are not valid: please correct the fields marked below.":
        "काही मूल्ये योग्य नाहीत: खाली खूण केलेल्या जागा दुरुस्त करा.",
    "{col}: can't be after today.": "{col}: आजनंतरची असू शकत नाही.",
    "{col}: must be more than 0.": "{col}: 0 पेक्षा जास्त असावे.",
    "{col}: can't be less than 0.": "{col}: 0 पेक्षा कमी असू शकत नाही.",
    "{col}: an animal can't be its own father.": "{col}: जनावर स्वतःचा पिता असू शकत नाही.",
    "{col}: {tag} is not a male.": "{col}: {tag} नर नाही.",
    "{col}: choose an animal from the list.": "{col}: यादीतून जनावर निवडा.",
    "{col}: choose one of the list.": "{col}: यादीतील एक निवडा.",
    "{col}: at most {n} litres in one session.": "{col}: एका वेळेस जास्तीत जास्त {n} लिटर.",
    "{col}: can't be before the date given.": "{col}: लस दिलेल्या तारखेच्या आधीची असू शकत नाही.",
    "{col}: {value} is not a number.": "{col}: {value} ही संख्या नाही.",
    "Choose the pregnancy status.": "गर्भधारणेची स्थिती निवडा.",
    "Choose at least one animal.": "किमान एक जनावर निवडा.",
    "Name: required.": "नाव: आवश्यक.",
    "Price: must be more than 0.": "किंमत: 0 पेक्षा जास्त असावी.",
    "Stock: can't be less than 0.": "साठा: 0 पेक्षा कमी असू शकत नाही.",
    "Category: choose one of the list.": "प्रकार: यादीतील एक निवडा.",
    "Unit: required.": "एकक: आवश्यक.",
    "Cross %": "संकर %",
    "{tag} already has the {session} milk record for {date}.": "{tag} ची {date} ची {session} दुधाची नोंद आधीच आहे.",
    "Open the saved record to change it": "बदलण्यासाठी आधीची नोंद उघडा",
    "This record is already saved.": "ही नोंद आधीच जतन केली आहे.",
    "Tag {tag}: the {session} milk record for {date} is already in the register.":
        "टॅग {tag}: {date} ची {session} दुधाची नोंद आधीच नोंदवहीत आहे.",
    "Tag {tag}: {session} milk for {date} appears more than once in this file (rows {rows}).":
        "टॅग {tag}: {date} चे {session} दूध या फाइलमध्ये एकापेक्षा जास्त वेळा आहे (ओळी {rows}).",
    "Nothing was imported: a milk record in this file was saved meanwhile by someone else. Check the file again.":
        "काहीही आयात झाले नाही: या फाइलमधील दुधाची एक नोंद दरम्यान दुसऱ्या कोणीतरी जतन केली. फाइल पुन्हा तपासा.",
    "Choose a quantity of 1 or more.": "1 किंवा जास्त संख्या निवडा.",
    "Only {n} of {product} in stock.": "{product} फक्त {n} साठ्यात आहे.",
    "Only {n} of {product} in stock; {c} already in your cart.": "{product} फक्त {n} साठ्यात आहे; {c} आधीच तुमच्या कार्टमध्ये आहेत.",
    "{product}: only {n} in stock, so your cart now has {n}.": "{product}: साठ्यात फक्त {n} आहे, म्हणून तुमच्या कार्टमध्ये आता {n} आहे.",
    "{product} is out of stock and was taken out of your cart.": "{product} साठ्यात नाही, म्हणून ते तुमच्या कार्टमधून काढले.",
    "Nothing was ordered yet. Check your cart and press Place order again.":
        "अजून काहीही ऑर्डर झालेले नाही. कार्ट तपासा आणि पुन्हा 'ऑर्डर द्या' दाबा.",
    # audit fixes 2 (Jan 2027)
    "Something went wrong on our side. Please go back and try again; if it happens again, tell the farm.":
        "आमच्याकडून काहीतरी चुकले. कृपया मागे जाऊन पुन्हा प्रयत्न करा; पुन्हा असे झाल्यास फार्मला कळवा.",
    "The price per litre must be below {max}.": "लिटरचा दर {max} पेक्षा कमी असावा.",
    "From {date}: {old} → {new} per litre. The deliveries from that date will be billed again. Press Save price again to confirm.":
        "{date} पासून: लिटरला {old} → {new}. त्या तारखेपासूनच्या डिलिव्हरीचे बिल पुन्हा केले जाईल. खात्री असल्यास पुन्हा 'दर जतन करा' दाबा.",
    "Remove {product} from your cart?": "{product} कार्टमधून काढायचे?",
    "Withdraw this report?": "ही तक्रार मागे घ्यायची?",
    "The stock changed to {n} since you opened this form (orders or returns). Check the stock and save again.":
        "हा फॉर्म उघडल्यानंतर साठा बदलून {n} झाला (ऑर्डर किंवा परत आलेला माल). साठा तपासा आणि पुन्हा जतन करा.",
    # the farm's own milk file (client import, Jan 2027)
    "A tag number chosen for a new animal is now used by another animal. Choose again.":
        "नवीन जनावरासाठी निवडलेला टॅग क्रमांक आता दुसऱ्या जनावराचा आहे. पुन्हा निवडा.",
    "Cell": "सेल",
    "Change the animals": "जनावरे बदला",
    "Choose a date.": "तारीख निवडा.",
    "Choose an animal for every name in the file first.": "आधी फाइलमधील प्रत्येक नावासाठी जनावर निवडा.",
    "Choose an animal, New animal or Leave out.": "जनावर, 'नवीन जनावर' किंवा 'वगळा' निवडा.",
    "Choose the farm's Excel file (.xlsx).": "फार्मची एक्सेल फाइल (.xlsx) निवडा.",
    "Close spellings": "जवळचे स्पेलिंग",
    "Different from the app: the app keeps its value": "अ‍ॅपपेक्षा वेगळे: अ‍ॅपमधील मूल्य तसेच राहते",
    "Download": "डाउनलोड करा",
    "Download the milk file": "दुधाची फाइल डाउनलोड करा",
    "First day": "पहिला दिवस",
    "For each name choose the animal it is, New animal, or Leave out (its milk is not imported). The choice is remembered for the next file. Nothing has been saved yet.":
        "प्रत्येक नावासाठी ते कोणते जनावर आहे ते निवडा, किंवा 'नवीन जनावर', किंवा 'वगळा' (त्याचे दूध आयात होत नाही). ही निवड पुढच्या फाइलसाठी लक्षात ठेवली जाते. अजून काहीही जतन केलेले नाही.",
    "In the app": "अ‍ॅपमध्ये",
    "In the file": "फाइलमध्ये",
    "In two columns of one animal: not saved": "एकाच जनावराच्या दोन स्तंभांत: जतन केले नाही",
    "Last day": "शेवटचा दिवस",
    "Leave out": "वगळा",
    "Left out": "वगळले",
    "Lists: one row per animal or record": "याद्या: प्रत्येक जनावर किंवा नोंदीसाठी एक ओळ",
    "Milk file": "दुधाची फाइल",
    "Milk file (.xlsx, up to 5 MB)": "दुधाची फाइल (.xlsx, 5 MB पर्यंत)",
    "Milk is saved only for a female.": "दूध फक्त मादीसाठी जतन होते.",
    "More than one animal has this number.": "हा क्रमांक एकापेक्षा जास्त जनावरांचा आहे.",
    "More than {n} times the average of the milk before and after it. Tick the ones that are right; the others are not saved.":
        "आधीच्या आणि नंतरच्या दुधाच्या सरासरीच्या {n} पटीपेक्षा जास्त. जी बरोबर आहेत त्यांवर खूण करा; बाकीची जतन होणार नाहीत.",
    "Name in the file": "फाइलमधील नाव",
    "New": "नवीन",
    "New animal": "नवीन जनावर",
    "Next: preview": "पुढे: पूर्वावलोकन",
    "No animal has this number in the main series; the suggested one has it in the K series.":
        "मुख्य मालिकेत या क्रमांकाचे जनावर नाही; सुचवलेल्या जनावराचा हा क्रमांक K मालिकेत आहे.",
    "Or": "किंवा",
    "Problems: not saved": "त्रुटी: जतन केले नाही",
    "Sex of a new animal": "नवीन जनावराचे लिंग",
    "Sheet {sheet}, cell {cell} ({name}, {date}, {session}): {value} L is more than {n} L in one session, so it is not saved.":
        "शीट {sheet}, सेल {cell} ({name}, {date}, {session}): {value} लि. हे एका वेळेच्या {n} लि. पेक्षा जास्त आहे, म्हणून जतन होणार नाही.",
    "Sheet {sheet}, cell {cell} ({name}, {date}, {session}): {value} is not a number of litres.":
        "शीट {sheet}, सेल {cell} ({name}, {date}, {session}): {value} ही लिटरची संख्या नाही.",
    "Sheet {sheet}, column {col} ({name}): no {session} column found, so this animal is not read.":
        "शीट {sheet}, स्तंभ {col} ({name}): {session} चा स्तंभ सापडला नाही, म्हणून हे जनावर वाचले नाही.",
    "Sheet {sheet}, column {col} ({name}): two {letter} columns.":
        "शीट {sheet}, स्तंभ {col} ({name}): दोन {letter} स्तंभ.",
    "Sheet {sheet}, column {col}: numbers under no animal's name; they are not read.":
        "शीट {sheet}, स्तंभ {col}: कोणत्याही जनावराच्या नावाखाली नसलेले आकडे; ते वाचले नाहीत.",
    "Sheet {sheet}, row {row}: milk without a date in {cell}; the row is not read.":
        "शीट {sheet}, ओळ {row}: {cell} मध्ये तारीख नसलेले दूध; ही ओळ वाचली नाही.",
    "Showing {shown} of {n}.": "{n} पैकी {shown} दाखवले.",
    "Tag number of a new animal": "नवीन जनावराचा टॅग क्रमांक",
    "The Excel file as the farm keeps it: a date column, then M / E / T under each animal's name. You say which animal each name is and see a preview: nothing is saved until you click Confirm import.":
        "फार्म ठेवते तशीच एक्सेल फाइल: तारखेचा स्तंभ, नंतर प्रत्येक जनावराच्या नावाखाली M / E / T. प्रत्येक नाव कोणते जनावर आहे ते तुम्ही सांगता आणि पूर्वावलोकन पाहता: 'आयात निश्चित करा' दाबेपर्यंत काहीही जतन होत नाही.",
    "The end date can't be before the start date.": "शेवटची तारीख सुरुवातीच्या तारखेच्या आधी असू शकत नाही.",
    "The farm's own milk file": "फार्मची स्वतःची दुधाची फाइल",
    "The file was removed. Nothing was imported.": "फाइल काढून टाकली. काहीही आयात झाले नाही.",
    "The same layout: a date column, then M / E / T for every animal that gave milk in these days, and the day's totals.":
        "तीच मांडणी: तारखेचा स्तंभ, नंतर या दिवसांत दूध दिलेल्या प्रत्येक जनावराचे M / E / T, आणि दिवसाची बेरीज.",
    "This is not the farm's milk file: no sheet has a date column with M / E / T under each animal's name.":
        "ही फार्मची दुधाची फाइल नाही: कोणत्याही शीटमध्ये तारखेचा स्तंभ आणि प्रत्येक जनावराच्या नावाखाली M / E / T नाही.",
    "This period makes a file larger than 4.4 MB, which can't be downloaded. Choose a shorter period.":
        "या कालावधीची फाइल 4.4.4 MB पेक्षा मोठी होते, ती डाउनलोड करता येत नाही. कमी कालावधी निवडा.",
    "Two new animals can't have the same tag number.": "दोन नवीन जनावरांचा टॅग क्रमांक एकच असू शकत नाही.",
    "Unusually high values": "नेहमीपेक्षा खूप जास्त आकडे",
    "Used only for New animal.": "फक्त 'नवीन जनावर' साठी वापरला जातो.",
    "Which animal is this?": "हे कोणते जनावर आहे?",
    "Zeros, blank cells and words such as closed are no record ({zeros} zeros). The T columns and the day totals are not read.":
        "शून्य, रिकामे सेल आणि closed सारखे शब्द म्हणजे नोंद नाही ({zeros} शून्य). T स्तंभ आणि दिवसाची बेरीज वाचली जात नाही.",
    "and": "आणि",
    "column": "स्तंभ",
    "sheet": "शीट",
    "{name}: {tag} is not a female, so its milk is not saved.":
        "{name}: {tag} मादी नाही, म्हणून त्याचे दूध जतन होणार नाही.",
    "{n} already in the app, skipped": "{n} आधीच अ‍ॅपमध्ये, वगळले",
    "{n} different from the app, the app keeps its value": "{n} अ‍ॅपपेक्षा वेगळे, अ‍ॅपमधील मूल्य तसेच राहते",
    "{n} in two columns of one animal, skipped": "{n} एकाच जनावराच्या दोन स्तंभांत, वगळले",
    "{n} milk records imported": "दुधाच्या {n} नोंदी आयात झाल्या",
    "{n} names in the file have no animal in the app yet.":
        "फाइलमधील {n} नावांसाठी अ‍ॅपमध्ये अजून जनावर नाही.",
    "{n} new animals added to the register": "नोंदवहीत {n} नवीन जनावरे जोडली",
    "{n} new, will be saved": "{n} नवीन, जतन होतील",
    "{n} records of animals left out": "वगळलेल्या जनावरांच्या {n} नोंदी",
    "{n} problems, not saved": "{n} त्रुटी, जतन होणार नाहीत",
    "{n} unusually high values not ticked, not saved": "खूण न केलेले {n} खूप जास्त आकडे, जतन केले नाहीत",
    "{n} unusually high, saved only if ticked": "{n} खूप जास्त, खूण केली तरच जतन होतील",
    "{tag} is not a female; milk is saved only for a female.": "{tag} मादी नाही; दूध फक्त मादीसाठी जतन होते.",
    # the farm's Cow Details file (client import, Jan 2027)
    "Already in the app": "आधीच अ‍ॅपमध्ये",
    "Another sheet has the same name: choose the same animal for both if they are one.":
        "दुसऱ्या शीटचे नावही हेच आहे: दोन्ही एकच जनावर असल्यास दोन्हींसाठी तेच जनावर निवडा.",
    "Choose the sex of the new animal.": "नवीन जनावराचे लिंग निवडा.",
    "Cow Details file": "गाईंच्या माहितीची फाइल",
    "Download the Cow Details file": "गाईंच्या माहितीची फाइल डाउनलोड करा",
    "Field": "माहिती",
    "Fields filled": "भरलेली माहिती",
    "For each name choose the animal it is, New animal, or Leave out (its sheet is not imported). The choice is remembered for the next file. Nothing has been saved yet.":
        "प्रत्येक नावासाठी ते कोणते जनावर आहे ते निवडा, किंवा 'नवीन जनावर', किंवा 'वगळा' (त्याची शीट आयात होत नाही). ही निवड पुढच्या फाइलसाठी लक्षात ठेवली जाते. अजून काहीही जतन केलेले नाही.",
    "Milk file or Cow Details file (.xlsx, up to 5 MB)":
        "दुधाची फाइल किंवा गाईंच्या माहितीची फाइल (.xlsx, 5 MB पर्यंत)",
    "Mothers not found: kept in the notes": "आई सापडली नाही: नोंदीत ठेवले",
    "Notes lines": "नोंदीच्या ओळी",
    "Nothing was imported: something in this file was saved meanwhile by someone else. Check the file again.":
        "काहीही आयात झाले नाही: या फाइलमधील काहीतरी दरम्यान दुसऱ्या कोणीतरी जतन केले. फाइल पुन्हा तपासा.",
    "One sheet per animal, with the same labels as the farm's file: details, calvings, health records, vaccinations and notes.":
        "प्रत्येक जनावराची एक शीट, फार्मच्या फाइलसारखीच शीर्षके: माहिती, वेत, आरोग्य नोंदी, लसीकरण आणि नोंदी.",
    # step 4C: births in Cow Details, the heat and calving file written back
    "Download the heat and calving file": "माज आणि वेताची फाइल डाउनलोड करा",
    "The same sheets as the farm's file: heats, services (Semens, Under Observation), calvings, calving problems and "
    "calves. The cycles and expected dates are Excel formulas.":
        "फार्मच्या फाइलसारख्याच शीट: माज, रेतन (Semens, Under Observation), वेत, वेतातील अडचणी आणि वासरे. चक्रे आणि "
        "अपेक्षित तारखा Excel सूत्रे आहेत.",
    "The heat and calving file would be larger than 4.4 MB, which can't be downloaded.":
        "माज आणि वेताची फाइल 4.4.4 MB पेक्षा मोठी होईल, ती डाउनलोड करता येत नाही.",
    "Sheet {sheet}, row {row}: the calving {value} has no day; it is kept in the notes and not saved.":
        "शीट {sheet}, ओळ {row}: {value} या वेताला दिवस नाही; ते नोंदींमध्ये ठेवले, जतन केले नाही.",
    "Sheet {sheet}, row {row}: {value} names a calf and a medicine or care, so it is not read as a calving; it is "
    "kept in the notes.":
        "शीट {sheet}, ओळ {row}: {value} मध्ये वासरू आणि औषध किंवा निगा दोन्ही आहेत, म्हणून ते वेत म्हणून वाचले नाही; "
        "ते नोंदींमध्ये ठेवले.",
    "{name}: the calving of {date} is written on a male animal; it is kept in the notes and not saved.":
        "{name}: {date} चे वेत नर जनावरावर लिहिले आहे; ते नोंदींमध्ये ठेवले, जतन केले नाही.",
    "{name}: the calving of {date} is less than a year after the animal's own birth; it is kept in the notes and "
    "not saved.":
        "{name}: {date} चे वेत जनावराच्या स्वतःच्या जन्मानंतर एका वर्षाच्या आत आहे; ते नोंदींमध्ये ठेवले, जतन केले नाही.",
    "{k} calvings, {a} abortions will be saved": "{k} वेते, {a} गर्भपात जतन होतील",
    "{k} calvings, {a} abortions imported": "{k} वेते, {a} गर्भपात आयात झाले",
    "{n} calving in the app gets empty fields filled": "अ‍ॅपमधील {n} वेताची रिकामी फील्ड भरली जातील",
    "{n} calvings in the app get empty fields filled": "अ‍ॅपमधील {n} वेतांची रिकामी फील्ड भरली जातील",
    "The dates also go into the cow's notes: until the app has one of these calvings, no import saves a calving "
    "near them.":
        "या तारखा गायीच्या नोंदींमध्येही जातात: अ‍ॅपमध्ये यांपैकी एक वेत येईपर्यंत कोणतीही आयात त्यांच्या जवळचे वेत "
        "जतन करत नाही.",
    "in the cow's notes": "गायीच्या नोंदींमध्ये",
    # the one import (2 Jan 2027)
    "Import": "आयात करा",
    "Export": "निर्यात",
    "Cow Details": "गाईंची माहिती (Cow Details)",
    "Heat and semen": "माज आणि रेतन",
    "Excel file (.xlsx, up to 4.4 MB)": "Excel फाइल (.xlsx, 4.4 MB पर्यंत)",
    "Import Cow Details first.": "आधी गाईंची माहिती (Cow Details) आयात करा.",
    "Choose what the file holds.": "फाइलमध्ये काय आहे ते निवडा.",
    "This is not a {chosen} file: it looks like the {found} file. Nothing was saved.":
        "ही {chosen} फाइल नाही: ती {found} फाइल दिसते. काहीही जतन केले नाही.",
    "A new animal's tag number is now used by another animal. Upload the file again.":
        "नवीन जनावराचा टॅग क्रमांक आता दुसऱ्या जनावराकडे आहे. फाइल पुन्हा अपलोड करा.",
    "Only what the app does not have yet is added, and empty fields are filled; a value in the app changes only with a "
    "tick. A name that is not sure is left out, with the reason, on the next page.":
        "अ‍ॅपमध्ये अजून नाही तेवढेच जोडले जाते आणि रिकामी माहिती भरली जाते; अ‍ॅपमधील मूल्य फक्त खूण केल्यावरच बदलते. "
        "खात्री नसलेले नाव वगळले जाते, त्याचे कारण पुढच्या पानावर दिसते.",
    # the animal export with filters (CUSTOM_EXPORT_PLAN.md)
    "Export with filters": "फिल्टरसह निर्यात",
    "Ready lists": "तयार याद्या",
    "Calving in the next 30 days": "पुढील 30 दिवसांत वेत",
    "Inseminated, result pending": "रेतन झाले, निकाल बाकी",
    "Heifers over 18 months": "18 महिन्यांवरील कालवडी",
    "Birth date": "जन्मतारीख",
    "In": "एकक",
    "years": "वर्षे",
    "months": "महिने",
    "3 to 6 years: from the 3rd birthday up to the 6th birthday": "3 ते 6 वर्षे: तिसऱ्या वाढदिवसापासून सहाव्या वाढदिवसापर्यंत",
    "Insemination (service)": "रेतन",
    "Semen or bull": "रेत किंवा वळू",
    "Only the latest service": "फक्त शेवटचे रेतन",
    "Result": "निकाल",
    "More filters": "आणखी फिल्टर",
    "Tag, name, other name or father": "टॅग, नाव, दुसरे नाव किंवा वडील",
    "Stage": "अवस्था",
    "Milk in a period": "एका कालावधीतील दूध",
    "Show animals": "जनावरे दाखवा",
    "Please correct the fields marked above.": "वर खूण केलेली माहिती दुरुस्त करा.",
    "{n} animal matches": "{n} जनावर जुळते",
    "{n} animals match": "{n} जनावरे जुळतात",
    "{n} animal has no birth date and is not in this list.": "{n} जनावराची जन्मतारीख नाही, ते या यादीत नाही.",
    "{n} animals have no birth date and are not in this list.": "{n} जनावरांची जन्मतारीख नाही, ती या यादीत नाहीत.",
    "{n} animal has no nakshatra and is not in this list.": "{n} जनावराचे नक्षत्र नाही, ते या यादीत नाही.",
    "{n} animals have no nakshatra and are not in this list.": "{n} जनावरांचे नक्षत्र नाही, ती या यादीत नाहीत.",
    "{n} animal has no breed and is not in this list.": "{n} जनावराची जात नाही, ते या यादीत नाही.",
    "{n} animals have no breed and are not in this list.": "{n} जनावरांची जात नाही, ती या यादीत नाहीत.",
    "Add them": "तीही जोडा",
    "Columns": "स्तंभ",
    "Download Excel": "एक्सेल डाउनलोड करा",
    "One row per animal, with the filters on a sheet of their own. A report, not for importing.":
        "प्रत्येक जनावरासाठी एक ओळ, फिल्टर वेगळ्या शीटवर. हा अहवाल आहे, आयातीसाठी नाही.",
    "Age in months": "वय (महिने)",
    "Nakshatra basis": "नक्षत्राचा आधार",
    "Typed": "टाइप केलेले",
    "Approximate (no birth time)": "अंदाजे (जन्मवेळ नाही)",
    "Number of services that fit": "जुळणाऱ्या रेतनांची संख्या",
    "Number of calvings": "वेतांची संख्या",
    "Milk in the period": "कालावधीतील दूध",
    "Days with milk": "दूध असलेले दिवस",
    "Litres per day with milk": "दूध असलेल्या दिवशी लिटर",
    "Services": "रेतने",
    "Filters": "फिल्टर",
    "A report, not for importing: the import reads the farm's own files.":
        "हा अहवाल आहे, आयातीसाठी नाही: आयात फार्मच्या स्वतःच्या फाइल्स वाचते.",
    "The file would be larger than 4.4 MB, which can't be downloaded. Choose fewer animals or columns.":
        "फाइल 4.4 MB पेक्षा मोठी होईल, ती डाउनलोड करता येत नाही. कमी जनावरे किंवा स्तंभ निवडा.",
    "The upper age can't be below the lower age.": "वरचे वय खालच्या वयापेक्षा कमी असू शकत नाही.",
    "Type a whole number.": "पूर्ण संख्या टाइप करा.",
    # files the client can go on filling (4E)
    "This file is larger than 4.4 MB. Start a new milk file: download this year's milk file below and go on in that "
    "one. Nothing was saved.":
        "ही फाइल 4.4 MB पेक्षा मोठी आहे. नवीन दूध फाइल सुरू करा: खाली या वर्षाची दूध फाइल डाउनलोड करा आणि त्यातच पुढे "
        "भरा. काहीही जतन केले नाही.",
    "How to keep the files": "फाइल्स कशा ठेवाव्यात",
    "Fill in and correct the Excel files, then import them again: only what is new is added, and a change is shown "
    "with a tick.":
        "एक्सेल फाइल्समध्ये भरा आणि दुरुस्त करा, मग त्या पुन्हा आयात करा: फक्त नवीन तेवढेच जोडले जाते, आणि बदल खुणेसह "
        "दिसतो.",
    "Corrected only in the app: it comes back as a difference. Deleted only in the app: it comes back as new.":
        "फक्त अ‍ॅपमध्ये दुरुस्त केले: ते फरक म्हणून परत दिसते. फक्त अ‍ॅपमध्ये हटवले: ते नवीन म्हणून परत येते.",
    "A new cow: copy the \"New animal\" sheet, one per cow, and fill in NAME. Each 1 January, start a new milk file "
    "from the milk export below.":
        "नवीन गाय: \"New animal\" शीटची प्रत करा, प्रत्येक गायीसाठी एक, आणि NAME भरा. दर 1 जानेवारीला खालील दूध "
        "निर्यातीतून नवीन दूध फाइल सुरू करा.",
    "The exports have empty rows to fill in; keep the sheet names and headings.":
        "निर्यात फाइल्समध्ये भरण्यासाठी रिकाम्या ओळी आहेत; शीटची नावे आणि शीर्षके तशीच ठेवा.",
    "Sheet {sheet}: fill in NAME, or the animal is not saved.": "शीट {sheet}: NAME भरा, नाहीतर जनावर जतन होत नाही.",
    # importing a grown or corrected file again (4D)
    "{n} service in the app gets its result from the file": "अ‍ॅपमधील {n} रेतनाला फाइलमधून निकाल मिळतो",
    "{n} services in the app get their result from the file": "अ‍ॅपमधील {n} रेतनांना फाइलमधून निकाल मिळतो",
    "{n} service in the app got its result from the file": "अ‍ॅपमधील {n} रेतनाला फाइलमधून निकाल मिळाला",
    "{n} services in the app got their result from the file": "अ‍ॅपमधील {n} रेतनांना फाइलमधून निकाल मिळाला",
    "Different from the app": "अ‍ॅपपेक्षा वेगळे",
    "Without a tick the app keeps its value. A tick uses the file's value, only if the app still has the value shown "
    "here.":
        "खूण न केल्यास अ‍ॅपमधील मूल्य कायम राहते. खूण केल्यास फाइलमधील मूल्य वापरले जाते, पण अ‍ॅपमध्ये अजूनही इथे "
        "दाखवलेले मूल्य असेल तरच.",
    "Use the file's value": "फाइलमधील मूल्य वापरा",
    "Lines {first}–{last} of {n}.": "{n} पैकी ओळी {first}–{last}.",
    "Newest first.": "नवीन आधी.",
    "Tick all": "सर्वांवर खूण करा",
    "\"Tick all\" ticks only the lines on this page. Import uses only the ticks on this page; lines on other pages keep "
    "the value in the app and come again with the next import.":
        "\"सर्वांवर खूण करा\" फक्त या पानावरील ओळींवर खूण करते. आयात फक्त या पानावरील खुणा वापरते; इतर पानांवरील ओळींचे "
        "अ‍ॅपमधील मूल्य कायम राहते आणि त्या पुढच्या आयातीत पुन्हा दिसतात.",
    "\"Tick all\" ticks every line of this list.": "\"सर्वांवर खूण करा\" या यादीतील प्रत्येक ओळीवर खूण करते.",
    "{n} value changed to the file's": "{n} मूल्य फाइलप्रमाणे बदलले",
    "{n} values changed to the file's": "{n} मूल्ये फाइलप्रमाणे बदलली",
    "In the app, not in this file": "अ‍ॅपमध्ये आहे, या फाइलमध्ये नाही",
    "Records of these animals between their first and last day in the file. Records typed in the app are listed too. "
    "Nothing is deleted.":
        "फाइलमधील पहिल्या आणि शेवटच्या दिवसादरम्यानच्या या जनावरांच्या नोंदी. अ‍ॅपमध्ये टाइप केलेल्या नोंदीही दिसतात. "
        "काहीही हटवले जात नाही.",
    "Value": "मूल्य",
    "The newest {n} are shown.": "सर्वात नवीन {n} दाखवल्या आहेत.",
    "Calving date": "वेताची तारीख",
    "Service": "रेतन",
    "Health record": "आरोग्य नोंद",
    "{animal}: {col} changed in the app after the summary, so the file's value was not used.":
        "{animal}: सारांशानंतर अ‍ॅपमध्ये {col} बदलले, म्हणून फाइलमधील मूल्य वापरले नाही.",
    "{animal}: {col} was not changed: {reason}": "{animal}: {col} बदलले नाही: {reason}",
    "{animal}, {date}: {col} is {mine} in the app and {theirs} in the file; the app keeps its value.":
        "{animal}, {date}: {col} अ‍ॅपमध्ये {mine} आणि फाइलमध्ये {theirs}; अ‍ॅपमधील मूल्य कायम राहते.",
    "{n} new record": "{n} नवीन नोंद",
    "{n} new records": "{n} नवीन नोंदी",
    "{n} name left out ({m} records)": "{n} नाव वगळले ({m} नोंदी)",
    "{n} names left out ({m} records)": "{n} नावे वगळली ({m} नोंदी)",
    "{n} row not saved": "{n} ओळ जतन केली नाही",
    "{n} rows not saved": "{n} ओळी जतन केल्या नाहीत",
    "{n} record saved": "{n} नोंद जतन झाली",
    "{n} records saved": "{n} नोंदी जतन झाल्या",
    "{n} record left out.": "{n} नोंद वगळली.",
    "{n} records left out.": "{n} नोंदी वगळल्या.",
    "{n} new animal has no sex in the file: it is saved as Female. Please check it after the import.":
        "{n} नवीन जनावराचे लिंग फाइलमध्ये नाही: ते मादी म्हणून जतन होईल. आयातीनंतर कृपया तपासा.",
    "{n} new animals have no sex in the file: they are saved as Female. Please check them after the import.":
        "{n} नवीन जनावरांचे लिंग फाइलमध्ये नाही: ती मादी म्हणून जतन होतील. आयातीनंतर कृपया तपासा.",
    "Please check": "कृपया तपासा",
    "The file gives no sex for these new animals, so they are saved as Female.":
        "फाइलमध्ये या नवीन जनावरांचे लिंग नाही, म्हणून ती मादी म्हणून जतन झाली.",
    "Or the tag number of another animal": "किंवा दुसऱ्या जनावराचा टॅग क्रमांक",
    "New animal? Add it under Cattle first, then import the same file again.":
        "नवीन जनावर? आधी जनावरे विभागात ते जोडा, मग तीच फाइल पुन्हा आयात करा.",
    "Save the choices": "निवडी जतन करा",
    "A choice is remembered: import the same file again, and only the missing rows are added.":
        "निवड लक्षात ठेवली जाते: तीच फाइल पुन्हा आयात करा, फक्त राहिलेल्या ओळी जोडल्या जातील.",
    "Add milk by hand": "दूध हाताने जोडा",
    "Names you matched": "तुम्ही जुळवलेली नावे",
    "Names a person chose for an animal. Remove only forgets the name: no records are deleted.":
        "एखाद्या व्यक्तीने जनावरासाठी निवडलेली नावे. काढल्याने फक्त नाव विसरले जाते: कोणतीही नोंद हटत नाही.",
    "Saved. Import the same file again: only the missing rows are added.":
        "जतन झाले. तीच फाइल पुन्हा आयात करा: फक्त राहिलेल्या ओळी जोडल्या जातील.",
    "No animal was chosen, so nothing was saved.": "कोणतेही जनावर निवडले नाही, म्हणून काहीही जतन झाले नाही.",
    "No animal has the tag number {tag}; that name was not saved.":
        "{tag} हा टॅग क्रमांक कोणत्याही जनावराचा नाही; ते नाव जतन झाले नाही.",
    "The name {name} is forgotten. No records were deleted.": "{name} हे नाव विसरले. कोणतीही नोंद हटवली नाही.",
    "It is spelled close to another animal's name or tag, so it is not guessed.":
        "याचे स्पेलिंग दुसऱ्या जनावराच्या नावाशी किंवा टॅगशी जवळचे आहे, म्हणून अंदाज केला नाही.",
    "Two sheets have this name, so it is not guessed.": "दोन शीटना हे नाव आहे, म्हणून अंदाज केला नाही.",
    "Its tag {tag} is already used, or two new animals would get it.":
        "याचा टॅग {tag} आधीच वापरात आहे, किंवा दोन नवीन जनावरांना तोच मिळेल.",
    "Not in the app: import Cow Details first, or choose the animal below.":
        "अ‍ॅपमध्ये नाही: आधी गाईंची माहिती (Cow Details) आयात करा, किंवा खाली जनावर निवडा.",
    "{tag} is not a female, so its milk is not saved.": "{tag} मादी नाही, म्हणून तिचे दूध जतन केले नाही.",
    "{animal}, {date}, {session}: {litres} litres is unusually high, so it is not saved. Add it by hand under Milk if "
    "it is right.":
        "{animal}, {date}, {session}: {litres} लिटर नेहमीपेक्षा खूप जास्त आहे, म्हणून जतन केले नाही. बरोबर असल्यास दूध "
        "विभागात हाताने जोडा.",
    "{animal}, {date}, {session}: {litres} in the file, {saved} in the app; the app keeps its value.":
        "{animal}, {date}, {session}: फाइलमध्ये {litres}, अ‍ॅपमध्ये {saved}; अ‍ॅपमधील मूल्य कायम राहते.",
    "{animal}, {date}, {session}: in two columns of one animal, so not saved.":
        "{animal}, {date}, {session}: एकाच जनावराच्या दोन स्तंभांत, म्हणून जतन केले नाही.",
    "{animal}: one calving written with different dates ({dates}), so none is saved. Add the right one in the app.":
        "{animal}: एक वेत वेगवेगळ्या तारखांनी लिहिले आहे ({dates}), म्हणून एकही जतन नाही. योग्य ते अ‍ॅपमध्ये जोडा.",
    "{date}: one calving written under two mothers ({animals}), so it is not saved.":
        "{date}: एक वेत दोन आयांच्या नावाखाली लिहिले आहे ({animals}), म्हणून जतन केले नाही.",
    "{animal}: {col} is {mine} in the app and {theirs} in the file; the app keeps its value.":
        "{animal}: {col} अ‍ॅपमध्ये {mine} आणि फाइलमध्ये {theirs}; अ‍ॅपमधील मूल्य कायम राहते.",
    "Add as new cow: {tag}": "नवीन गाय म्हणून जोडा: {tag}",
    "Add all names not in the app as new cows": "अ‍ॅपमध्ये नसलेली सर्व नावे नवीन गायी म्हणून जोडा",
    '"Add as new cow" adds it as a female cow, Active, with the tag and name from the file.':
        '"नवीन गाय म्हणून जोडा" ती मादी गाय म्हणून, सक्रिय, फाइलमधील टॅग आणि नावासह जोडते.',
    '"Add all names not in the app as new cows" only fills in the choices; nothing is saved until you click Save the '
    'choices.':
        '"अ‍ॅपमध्ये नसलेली सर्व नावे नवीन गायी म्हणून जोडा" फक्त निवडी भरते; "निवडी जतन करा" दाबेपर्यंत काहीही जतन होत '
        'नाही.',
    '"Add as new cow" is chosen for every name not in the app. Check the choices, then click Save the choices. Nothing '
    'has been saved yet.':
        'अ‍ॅपमध्ये नसलेल्या प्रत्येक नावासाठी "नवीन गाय म्हणून जोडा" निवडले आहे. निवडी तपासा, मग "निवडी जतन करा" दाबा. '
        'अजून काहीही जतन झालेले नाही.',
    "The tag {tag} is already used by another animal, so {name} was not added.":
        "{tag} हा टॅग दुसऱ्या जनावराकडे आहे, म्हणून {name} जोडले नाही.",
    "{n} new cow added.": "{n} नवीन गाय जोडली.",
    "{n} new cows added.": "{n} नवीन गायी जोडल्या.",
    "{animal}: the file says dead; the app keeps its status.":
        "{animal}: फाइलमध्ये मृत लिहिले आहे; अ‍ॅपमधील स्थिती कायम राहते.",
    "{n} line under DELIVERY DETAILS kept in the notes": "DELIVERY DETAILS खालील {n} ओळ नोंदींमध्ये ठेवली",
    "{n} lines under DELIVERY DETAILS kept in the notes": "DELIVERY DETAILS खालील {n} ओळी नोंदींमध्ये ठेवल्या",
    "Only empty fields are filled: a value already in the app stays. No animal becomes Sold: the client's words go into the notes.":
        "फक्त रिकामी माहिती भरली जाते: अ‍ॅपमध्ये आधीच असलेले मूल्य तसेच राहते. कोणतेही जनावर 'विकले' होत नाही: ग्राहकाचे शब्द नोंदीत जातात.",
    "Or the Cow Details file: one sheet per animal, with its details and medicines.":
        "किंवा गाईंच्या माहितीची फाइल: प्रत्येक जनावराची एक शीट, त्याची माहिती आणि औषधांसह.",
    "Saved as Dead": "'मृत' म्हणून जतन",
    "Sheet {sheet}, row {row}: {value} has a wrong date; not read.":
        "शीट {sheet}, ओळ {row}: {value} ची तारीख चुकीची आहे; वाचले नाही.",
    "Sheet {sheet}, row {row}: {value} has no date and no date above it; not read.":
        "शीट {sheet}, ओळ {row}: {value} ला तारीख नाही आणि वरच्या ओळीतही तारीख नाही; वाचले नाही.",
    "Sheet {sheet}, row {row}: {value} is not a date or a medicine; not read.":
        "शीट {sheet}, ओळ {row}: {value} ही तारीख किंवा औषध नाही; वाचले नाही.",
    "Sheet {sheet}, row {row}: {value}: the end date {end} is before the start date {start}; not read.":
        "शीट {sheet}, ओळ {row}: {value}: शेवटची तारीख {end} सुरुवातीच्या तारखेच्या {start} आधी आहे; वाचले नाही.",
    "Sheet {sheet}: the title says {title} and the NAME cell {cell}; the title's number is used.":
        "शीट {sheet}: शीर्षकात {title} आणि NAME सेलमध्ये {cell} आहे; शीर्षकातील क्रमांक वापरला.",
    "Sheets {first} and {second} of one animal differ in {field}: {a} / {b}; the first is used.":
        "एकाच जनावराच्या {first} आणि {second} शीटमध्ये {field} वेगळे आहे: {a} / {b}; पहिले वापरले.",
    "Sold marks: not a status, only in the notes": "विक्रीच्या खुणा: स्थिती नाही, फक्त नोंदीत",
    "The Cow Details file would be larger than 4.4 MB, which can't be downloaded.":
        "गाईंच्या माहितीची फाइल 4.4.4 MB पेक्षा मोठी होईल, ती डाउनलोड करता येत नाही.",
    "The app keeps its status": "अ‍ॅपमधील स्थिती तशीच राहते",
    "The farm's own Excel files": "फार्मच्या स्वतःच्या एक्सेल फाइल",
    "The file has records after this date: it stays Active":
        "फाइलमध्ये या तारखेनंतरच्या नोंदी आहेत: ते 'सक्रिय' राहते",
    "What happens": "काय होते",
    "not a status, kept in the notes": "स्थिती नाही, नोंदीत ठेवले",
    "{name}: the mother {mother} is not a female, so she is not linked.":
        "{name}: आई {mother} मादी नाही, म्हणून जोडली नाही.",
    "{n} animals in the app get empty fields or notes filled":
        "अ‍ॅपमधील {n} जनावरांची रिकामी माहिती किंवा नोंदी भरल्या जातील",
    "{n} animals left out": "{n} जनावरे वगळली",
    "{n} health records and {m} vaccinations imported": "{n} आरोग्य नोंदी आणि {m} लसीकरणे आयात झाली",
    "{n} health records, {m} vaccinations, will be saved": "{n} आरोग्य नोंदी, {m} लसीकरणे जतन होतील",
    "{n} new animals": "{n} नवीन जनावरे",
    "{n} sheets, {m} of them empty": "{n} शीट, त्यापैकी {m} रिकाम्या",
    "{n} sold marks, only in the notes": "विक्रीच्या {n} खुणा, फक्त नोंदीत",
    "{n} new animal": "{n} नवीन जनावर",
    "{n} animal in the app gets empty fields or notes filled": "अ‍ॅपमधील {n} जनावराची रिकामी माहिती किंवा नोंदी भरल्या जातील",
    "{n} sold mark, only in the notes": "विक्रीची {n} खूण, फक्त नोंदीत",
    "{n} animal left out": "{n} जनावर वगळले",
    "{n} new animal added to the register": "नोंदवहीत {n} नवीन जनावर जोडले",
    # step 3B: Sold and Dead animals, set all sexes, nakshatra spellings
    "A Sold or Dead animal keeps its profile, records, milk totals and exports. It is left out of herd counts and "
    "reminders. Back to Active brings everything back and empties the date and note.":
        "विकलेल्या किंवा मृत जनावराची माहिती, नोंदी, दुधाची बेरीज आणि एक्सपोर्ट राहतात. ते कळपाच्या मोजणीतून आणि "
        "आठवणींमधून वगळले जाते. पुन्हा सक्रिय केल्यावर सर्व परत येते आणि तारीख व टीप रिकामी होते.",
    "A second name the farm uses.": "फार्मवर वापरले जाणारे दुसरे नाव.",
    "Animal deleted.": "जनावर काढून टाकले.",
    "As written, for example 2:30am or 1 to 3am.": "लिहिल्याप्रमाणे, उदा. पहाटे 2:30 किंवा 1 ते 3.",
    "Birth time": "जन्माची वेळ",
    "Change status of many animals": "अनेक जनावरांची स्थिती बदला",
    "Date sold or died": "विक्री किंवा मृत्यूची तारीख",
    "Delete this animal? This cannot be undone.": "हे जनावर काढून टाकायचे? हे परत करता येणार नाही.",
    "Delete {animal}? This cannot be undone.": "{animal} काढून टाकायचे? हे परत करता येणार नाही.",
    "Empty: an animal already Sold or Dead keeps its own date. Active empties it.":
        "रिकामे: आधीच विकलेल्या किंवा मृत जनावराची स्वतःची तारीख राहते. सक्रिय केल्यास ती रिकामी होते.",
    "Empty: an animal already Sold or Dead keeps its own note. Active empties it.":
        "रिकामे: आधीच विकलेल्या किंवा मृत जनावराची स्वतःची टीप राहते. सक्रिय केल्यास ती रिकामी होते.",
    "In the client's file": "क्लायंटच्या फाइलमध्ये",
    "Marked sold in the client's file": "क्लायंटच्या फाइलमध्ये विकले अशी खूण",
    "New status": "नवीन स्थिती",
    "Next: check": "पुढे: तपासा",
    "Note on sale or death": "विक्री किंवा मृत्यूची टीप",
    "Nothing has been saved yet. All are saved together, or none if the status of one was changed meanwhile.":
        "अजून काहीही जतन झालेले नाही. सर्व एकत्र जतन होतील, किंवा मधल्या काळात एकाची स्थिती बदलली असेल तर एकही नाही.",
    "Nothing was saved: the status of {tags} was changed meanwhile. Check it and choose again.":
        "काहीही जतन झाले नाही: मधल्या काळात {tags} ची स्थिती बदलली. तपासून पुन्हा निवडा.",
    "Nothing was saved: the status of {tags} was changed meanwhile. Check the list and choose again.":
        "काहीही जतन झाले नाही: मधल्या काळात {tags} ची स्थिती बदलली. यादी तपासून पुन्हा निवडा.",
    "Now": "सध्या",
    "Only for Sold or Dead; emptied when Active.": "फक्त विकलेले किंवा मृत यासाठी; सक्रिय केल्यावर रिकामे होते.",
    "Other name": "दुसरे नाव",
    "Records after the date are only a warning: they are kept, and you can still save.":
        "तारखेनंतरच्या नोंदी फक्त इशारा आहेत: त्या राहतात, आणि तुम्ही तरीही जतन करू शकता.",
    "Search tag or name": "टॅग किंवा नाव शोधा",
    "Set all empty to Female": "सर्व रिकामे मादी करा",
    "Set all empty to Male": "सर्व रिकामे नर करा",
    "Sheet {sheet}: the nakshatra {value} is not clear; it is kept in the notes and not saved.":
        "शीट {sheet}: नक्षत्र {value} स्पष्ट नाही; ते नोंदीत ठेवले आहे आणि जतन केलेले नाही.",
    "Shown: Active animals with a sold mark from the client's file, and the client's words.":
        "दाखवलेली: क्लायंटच्या फाइलमध्ये विक्रीची खूण असलेली सक्रिय जनावरे, आणि क्लायंटचे शब्द.",
    "Status saved.": "स्थिती जतन झाली.",
    "Status changed for {n} animal.": "{n} जनावराची स्थिती बदलली.",
    "Status changed for {n} animals.": "{n} जनावरांची स्थिती बदलली.",
    "The button fills only the empty ones; each can still be changed before the preview.":
        "बटण फक्त रिकामे भरते; पूर्वावलोकनापूर्वी प्रत्येक अजूनही बदलता येते.",
    "Their date and note of sale or death are emptied.": "त्यांची विक्री किंवा मृत्यूची तारीख व टीप रिकामी होईल.",
    "Tick at least one animal.": "किमान एक जनावर निवडा.",
    "Tick the animals, then choose the new status below. Nothing is saved before you check and confirm.":
        "जनावरे निवडा, मग खाली नवीन स्थिती निवडा. तपासून खात्री करेपर्यंत काहीही जतन होत नाही.",
    "Warning": "इशारा",
    "empty: each keeps its own": "रिकामे: प्रत्येकाचे स्वतःचे राहते",
    "time": "वेळ",
    "{col}: before the date of birth of {tags}.": "{col}: {tags} च्या जन्मतारखेपूर्वी.",
    "{col}: can't be before the date of birth.": "{col}: जन्मतारखेपूर्वी असू शकत नाही.",
    "{tag} can't be deleted: it has records, calves, tasks, heats or calvings. Change its status to Sold or Dead "
    "instead.": "{tag} काढून टाकता येत नाही: त्याच्या नोंदी, वासरे, कामे, माज किंवा वेताच्या नोंदी आहेत. त्याऐवजी "
                "स्थिती विकले किंवा मृत करा.",
    "{n} new animal has no sex yet.": "{n} नवीन जनावराचे लिंग अजून निवडलेले नाही.",
    "{n} new animals have no sex yet.": "{n} नवीन जनावरांचे लिंग अजून निवडलेले नाही.",
    "Change {n} animal to {status}?": "{n} जनावराची स्थिती {status} करायची?",
    "Change {n} animals to {status}?": "{n} जनावरांची स्थिती {status} करायची?",
    "Last milk": "शेवटचे दूध",
    "Last health record": "शेवटची आरोग्य नोंद",
    "Last vaccination": "शेवटचे लसीकरण",
    "Last feeding": "शेवटचा आहार",
    "Last breeding record": "शेवटची प्रजनन नोंद",
    "Last heat": "शेवटचा माज",
    "Last calving": "शेवटचे वेत",
    # step 3C: the birth nakshatra from the birth time
    "Animals whose saved nakshatra is not the one worked out from the birth date and time. Nothing is changed by "
    "itself: tick the ones to change and press Use calculated. A nakshatra typed by hand or given by the client stays "
    "until then.": "ज्या जनावरांचे जतन केलेले नक्षत्र जन्मतारीख आणि वेळेवरून काढलेल्या नक्षत्राशी जुळत नाही. आपोआप काहीही "
                   "बदलत नाही: बदलायची जनावरे निवडा आणि 'काढलेले वापरा' दाबा. हाताने लिहिलेले किंवा क्लायंटने दिलेले "
                   "नक्षत्र तोपर्यंत तसेच राहते.",
    "Approximate: no birth time.": "अंदाजे: जन्माची वेळ नाही.",
    "At sunrise: {name}.": "सूर्योदयाला: {name}.",
    "Between {start} and {end}:": "{start} ते {end}:",
    "Calculated": "काढलेले",
    "Calculated for {time}.": "{time} साठी काढलेले.",
    "Calculated: {calc}. Saved: {saved}.": "काढलेले: {calc}. जतन केलेले: {saved}.",
    "Close to a change ({time}). Please check your panchang.": "बदलाच्या जवळ ({time}). कृपया पंचांग तपासा.",
    "For example 2:30 AM or 1 AM to 4 AM. After midnight, use the new date.":
        "उदा. 2:30 AM किंवा 1 AM ते 4 AM. मध्यरात्रीनंतर नवी तारीख लिहा.",
    "Left blank, it is worked out from the date of birth and time.": "रिकामे ठेवल्यास जन्मतारीख आणि वेळेवरून काढले जाते.",
    "Nakshatra check": "नक्षत्र तपासणी",
    "No differences: every saved nakshatra fits its birth date and time.":
        "फरक नाही: प्रत्येक जतन केलेले नक्षत्र जन्मतारीख आणि वेळेशी जुळते.",
    "Only the ticked animals change, and only if nobody changed them meanwhile.":
        "फक्त निवडलेली जनावरे बदलतात, आणि मधल्या काळात कोणी बदलली नसतील तरच.",
    "Profile": "माहिती",
    "Saved": "जतन केलेले",
    "That day": "त्या दिवशी",
    "The birth time can't be read, so it is not used.": "जन्माची वेळ वाचता येत नाही, म्हणून ती वापरली नाही.",
    "The client wrote the nakshatra of that morning's sunrise until 2023, so these may not be slips.":
        "2023 पर्यंत क्लायंट त्या सकाळच्या सूर्योदयाचे नक्षत्र लिहीत असे, म्हणून या चुका नसू शकतात.",
    "The client's file names a nakshatra that is not clear, so none is worked out by itself.":
        "क्लायंटच्या फाइलमधील नक्षत्र स्पष्ट नाही, म्हणून आपोआप काढले जात नाही.",
    "Use calculated": "काढलेले वापरा",
    "Worked out by the app before at 6:00 AM, without the birth time or sunrise.":
        "अ‍ॅपने आधी सकाळी 6:00 वाजता काढलेले, जन्माची वेळ किंवा सूर्योदय न पाहता.",
    "approximate: no birth time": "अंदाजे: जन्माची वेळ नाही",
    "then {name}": "नंतर {name}",
    "then {name} until {time}": "नंतर {time} पर्यंत {name}",
    "{col}: can't be later than now.": "{col}: आत्तापेक्षा नंतरची असू शकत नाही.",
    "{col}: give the date of birth too.": "{col}: जन्मतारीखही द्या.",
    "{col}: write AM or PM.": "{col}: AM किंवा PM लिहा.",
    "{col}: {value} is not a time, for example 2:30 AM or 1 AM to 4 AM.":
        "{col}: {value} ही वेळ नाही, उदा. 2:30 AM किंवा 1 AM ते 4 AM.",
    "{name} all day.": "दिवसभर {name}.",
    "{name} all the time.": "संपूर्ण वेळ {name}.",
    "{name} until {time}": "{time} पर्यंत {name}",
    "Not possible on that date or time": "त्या तारखेला किंवा वेळेला शक्य नाही",
    "Nakshatra at sunrise that day": "त्या दिवशी सूर्योदयाचे नक्षत्र",
    "Calculated earlier at 6:00 AM": "आधी सकाळी 6:00 वाजता काढलेले",
    "Nakshatra changed for {n} animal.": "{n} जनावराचे नक्षत्र बदलले.",
    "Nakshatra changed for {n} animals.": "{n} जनावरांचे नक्षत्र बदलले.",
    "{n} animal was changed meanwhile and is left as it is.": "{n} जनावर मधल्या काळात बदलले, म्हणून तसेच ठेवले.",
    "{n} animals were changed meanwhile and are left as they are.": "{n} जनावरे मधल्या काळात बदलली, म्हणून तशीच ठेवली.",
    # step 4A: the heat, semen and calving file (the screens say वेत for calving, never delivery)
    "Added to the notes": "नोंदीत जोडले",
    "Already marked": "आधीच खूण आहे",
    "Also written as": "असेही लिहिले आहे",
    "Animals and where they are written": "जनावरे आणि ती कुठे लिहिली आहेत",
    "Check the mother: not saved": "आई तपासा: जतन केले नाही",
    "Confirmed services without a calving date": "वेताच्या तारखेशिवाय निश्चित रेतन",
    "Dates and where they are written": "तारखा आणि त्या कुठे लिहिल्या आहेत",
    "For each animal choose which one it is, New animal, or Leave out (its heats, services and calvings are not "
    "imported). One question covers every way the file writes it. The choice is remembered for the next file. Nothing "
    "has been saved yet.": "प्रत्येक जनावरासाठी ते कोणते आहे, नवीन जनावर, किंवा वगळा निवडा (त्याचे माज, रेतन आणि वेत "
                           "आयात होत नाहीत). फाइल ते कसेही लिहो, एकच प्रश्न. ही निवड पुढच्या फाइलसाठी लक्षात राहते. अजून "
                           "काहीही जतन झालेले नाही.",
    "Heat and calving file": "माज आणि वेताची फाइल",
    "Its row stands between two numbers above 100: it may be the suggested one.":
        "त्याची ओळ 100 पेक्षा मोठ्या दोन क्रमांकांच्या मध्ये आहे: ते सुचवलेले जनावर असू शकते.",
    "Milk, Cow Details, or heat and calving file (.xlsx, up to 5 MB)":
        "दूध, गायींची माहिती, किंवा माज आणि वेताची फाइल (.xlsx, 5 MB पर्यंत)",
    "Nothing in the app is changed: only what it doesn't have yet is added. No animal becomes Sold. A calving with two "
    "dates or two mothers is listed, not saved: add the right one in the app.":
        "अ‍ॅपमधील काहीही बदलत नाही: फक्त जे अजून नाही ते जोडले जाते. कोणतेही जनावर विकले होत नाही. दोन तारखा किंवा "
        "दोन आया असलेले वेत यादीत दाखवले जाते, जतन होत नाही: योग्य ते अ‍ॅपमध्ये जोडा.",
    "Older than 320 days with nothing after them in the file: saved as Not pregnant, with a note.":
        "320 दिवसांपेक्षा जुने आणि फाइलमध्ये नंतर काहीच नाही: 'गाभण नाही' म्हणून टिपेसह जतन.",
    "One calving day is under one cow in Delivery Details and under another cow in the other sheets. Add it in the app "
    "under the right mother.": "एका वेताचा दिवस Delivery Details मध्ये एका गायीखाली आणि इतर शीटमध्ये दुसऱ्या गायीखाली "
                               "आहे. तो अ‍ॅपमध्ये योग्य आईखाली जोडा.",
    "Or the heat, semen and calving file: heats, services, calvings, calving problems and calves.":
        "किंवा माज, रेतन आणि वेताची फाइल: माज, रेतन, वेत, वेतातील अडचणी आणि वासरे.",
    "Services without a result": "निकाल नसलेले रेतन",
    "Services: {c} confirmed, {p} pending, {n} not pregnant": "रेतन: {c} निश्चित, {p} बाकी, {n} गाभण नाही",
    "Sheet {sheet}, cell {cell}: the mother {value} is not a female, so she is not linked.":
        "शीट {sheet}, सेल {cell}: आई {value} मादी नाही, म्हणून जोडली नाही.",
    "Sheet {sheet}, cell {cell}: {value} has no calving date; not saved.":
        "शीट {sheet}, सेल {cell}: {value} ला वेताची तारीख नाही; जतन केले नाही.",
    "Their calving is listed above and not saved, so the service is saved as Confirmed without a calving date. Add the "
    "date in the app.": "त्यांचे वेत वर यादीत आहे आणि जतन झालेले नाही, म्हणून रेतन वेताच्या तारखेशिवाय 'निश्चित' म्हणून "
                        "जतन होते. तारीख अ‍ॅपमध्ये जोडा.",
    "This is not one of the farm's files: no sheet has dates with M / E / T under each animal's name (milk), no sheet "
    "has the NAME and MEDICINE labels (Cow Details), and it doesn't have the heat, semen and calving sheets.":
        "ही फार्मची फाइल नाही: कोणत्याही शीटमध्ये प्रत्येक जनावराच्या नावाखाली M / E / T सह तारखा नाहीत (दूध), NAME "
        "आणि MEDICINE लेबल असलेली शीट नाही (गायींची माहिती), आणि माज, रेतन व वेताच्या शीट नाहीत.",
    "Two calvings of one cow less than 240 days apart, in the file or in the app, or a calf of hers born on another "
    "day. Add the right date in the app.": "एका गायीची दोन वेते 240 दिवसांपेक्षा कमी अंतरावर, फाइलमध्ये किंवा "
                                           "अ‍ॅपमध्ये, किंवा तिचे वासरू दुसऱ्या दिवशी जन्मलेले. योग्य तारीख अ‍ॅपमध्ये जोडा.",
    "Two dates for one calving: none saved": "एका वेताच्या दोन तारखा: एकही जतन नाही",
    "a calf's birth date": "वासराची जन्मतारीख",
    "calving {date}?": "वेत {date}?",
    "in the app": "अ‍ॅपमध्ये",
    "service {date}": "रेतन {date}",
    "{n} calving problems, {m} mothers of calves": "वेतातील {n} अडचणी, वासरांच्या {m} आया",
    "{n} calvings to check, not saved": "तपासायची {n} वेते, जतन नाहीत",
    "{n} heats, {m} services, {k} calvings, {a} abortions imported": "{n} माज, {m} रेतन, {k} वेते, {a} गर्भपात आयात झाले",
    "{n} heats, {m} services, {k} calvings, {a} abortions will be saved":
        "{n} माज, {m} रेतन, {k} वेते, {a} गर्भपात जतन होतील",
    "Sheet {sheet}, cell {cell}: {value} is not a date; not read.": "शीट {sheet}, सेल {cell}: {value} ही तारीख नाही; वाचले नाही.",
    "Sheet {sheet}, cell {cell}: {value} is after today; not saved.":
        "शीट {sheet}, सेल {cell}: {value} आजच्या नंतरची आहे; जतन केले नाही.",
    "Sheet {sheet}, cell {cell}: {value} breaks the order of the rows (a wrong year?); not saved.":
        "शीट {sheet}, सेल {cell}: {value} ओळींचा क्रम मोडते (चुकीचे वर्ष?); जतन केले नाही.",
    "Sheet {sheet}, cell {cell}: {value} breaks the order of the row (a wrong year?); not saved.":
        "शीट {sheet}, सेल {cell}: {value} ओळीचा क्रम मोडते (चुकीचे वर्ष?); जतन केले नाही.",
    "Sheet {sheet}, cell {cell}: {value} is not a calving date; not saved.":
        "शीट {sheet}, सेल {cell}: {value} ही वेताची तारीख नाही; जतन केले नाही.",
    "Sheet {sheet}, cell {cell}: the nakshatra {value} is not clear; it is kept in the notes and not saved.":
        "शीट {sheet}, सेल {cell}: नक्षत्र {value} स्पष्ट नाही; ते नोंदीत ठेवले आहे आणि जतन केलेले नाही.",
    "Sheet {sheet}, row {row}: dates without an animal; not read.": "शीट {sheet}, ओळ {row}: जनावराशिवाय तारखा; वाचले नाही.",
    "Sheet {sheet}, cell {cell}: {value} has no date that can be read; not saved.":
        "शीट {sheet}, सेल {cell}: {value} मध्ये वाचता येईल अशी तारीख नाही; जतन केले नाही.",
    "Sheet {sheet}, cell {cell}: {value} is not a heat date; not saved.":
        "शीट {sheet}, सेल {cell}: {value} ही माजाची तारीख नाही; जतन केले नाही.",
    "Sheet {sheet}, cell {cell}: {value} has no service date before it; not read.":
        "शीट {sheet}, सेल {cell}: {value} च्या आधी रेतनाची तारीख नाही; वाचले नाही.",
    # step 4B: heats and calvings on the app's screens (calving = वेत)
    "Abortion": "गर्भपात",
    "Calf's nakshatra": "वासराचे नक्षत्र",
    "Calf's sex": "वासराचे लिंग",
    "Calving or abortion": "वेत किंवा गर्भपात",
    "Calvings": "वेत",
    "Check the dates: {tag} has another calving on {date}, less than 240 days away.":
        "तारखा तपासा: {tag} चे दुसरे वेत {date} रोजी आहे, 240 दिवसांपेक्षा कमी अंतरावर.",
    "Heat": "माज",
    "Heats": "माज",
    "Its calving is kept.": "त्याचे वेत ठेवले आहे.",
    "Left blank: the calf's own when it was born that day, else the one worked out from the date.":
        "रिकामे ठेवल्यास: त्या दिवशी जन्मलेल्या वासराचे स्वतःचे, नाहीतर तारखेवरून काढलेले.",
    "Linked to the service of {date}; its actual calving is set.": "{date} च्या रेतनाशी जोडले; त्याचे प्रत्यक्ष वेत नोंदवले.",
    "Semen from": "रेत कुठून",
    "The calving of {date} is kept (it has details); only its link to the service is removed.":
        "{date} चे वेत ठेवले आहे (त्यात माहिती आहे); फक्त रेतनाशी असलेला दुवा काढला.",
    "The service has no actual calving now.": "आता या रेतनाला प्रत्यक्ष वेत नाही.",
    "The service's actual calving, and a twin, moved to {date} too.":
        "रेतनाचे प्रत्यक्ष वेत, आणि जुळे, {date} वर हलवले.",
    "Until": "पर्यंत",
    "approximate": "अंदाजे",
    "calving": "वेत",
    "calvings": "वेत",
    "heat": "माज",
    "heats": "माज",
    "{col}: a cow can't be her own calf.": "{col}: गाय स्वतःचे वासरू असू शकत नाही.",
    "{col}: can't be before the date.": "{col}: तारखेपूर्वी असू शकत नाही.",
    "{col}: one calf can't belong to several cows.": "{col}: एक वासरू अनेक गायींचे असू शकत नाही.",
    "{col}: {tag} is another cow's calf.": "{col}: {tag} दुसऱ्या गायीचे वासरू आहे.",
    "The calving moved to {date} with it.": "वेतही {date} वर हलवले.",
    "The {n} calvings of this service moved to {date} with it.": "या रेतनाची {n} वेते {date} वर हलवली.",
}

MONTHS_MR = ["जाने", "फेब्रु", "मार्च", "एप्रि", "मे", "जून", "जुलै", "ऑग", "सप्टें", "ऑक्टो", "नोव्हें", "डिसें"]
WEEKDAYS_MR = ["सोम", "मंगळ", "बुध", "गुरु", "शुक्र", "शनि", "रवि"]  # Monday first, like date.weekday()


# ---------------------------------------------------------------- names written by sound (Marathi letters)
# People's, animals' and places' names are not translated (Patil is not "a village headman"): they are written in
# Marathi letters by sound. Google Input Tools does it best; when it can't be reached, translit_local's rules do it
# for that page only (never saved, so Google is asked again later). Tokens that are not words stay as typed and are
# never sent anywhere: phone numbers, emails, links, pincodes, tag and ID numbers, short capital abbreviations.
DEVANAGARI = re.compile(r"[\u0900-\u097F]")
_KEEP = re.compile(r"""(?x)
    [^@\s]+@[^@\s]+          # an email
  | (?:https?://|www\.)\S+    # a link
  | \S*\d\S*                  # anything with a digit: phone, pincode, tag (GIR-101), house number, INAPH
  | [A-Z]{2,3}                 # a short capital abbreviation: HF, NDDB-like
""")


def keep_as_typed(token):
    """True for a token that must stay as typed (and is never sent to a service): also a word in Marathi letters
    already, or with letters beyond plain English ones (Zoë, José), which the rules and Google can't write."""
    return bool(_KEEP.fullmatch(token)) or bool(re.search(r"[^\x00-\x7f]", token))


def name_words(text):
    """The words of a name or address that are written by sound (lower case, each once)."""
    out = []
    for chunk in text.split():
        if keep_as_typed(chunk.strip(".,;:()")):
            continue
        out += [w.lower() for w in re.findall(r"[A-Za-z]+", chunk)]
    return list(dict.fromkeys(out))


def by_sound(text, lookup):
    """`text` with each word that name_words finds replaced by lookup(word) (None: the word stays as typed)."""
    def chunk(c):
        if keep_as_typed(c.strip(".,;:()")):
            return c
        return re.sub(r"[A-Za-z]+", lambda m: lookup(m.group(0).lower()) or m.group(0), c)
    return re.sub(r"\S+", lambda m: chunk(m.group(0)), text)


_V = {"a": "", "aa": "ा", "i": "ि", "ee": "ी", "ii": "ी", "u": "ु", "oo": "ू", "uu": "ू", "e": "े", "ai": "ै",
      "o": "ो", "au": "ौ"}
_V_START = {"a": "अ", "aa": "आ", "i": "इ", "ee": "ई", "ii": "ई", "u": "उ", "oo": "ऊ", "uu": "ऊ", "e": "ए",
            "ai": "ऐ", "o": "ओ", "au": "औ"}
_C = {"ksh": "क्ष", "chh": "छ", "kh": "ख", "gh": "घ", "ch": "च", "jh": "झ", "th": "थ", "dh": "ध", "ph": "फ",
      "bh": "भ", "sh": "श", "k": "क", "g": "ग", "c": "क", "j": "ज", "t": "त", "d": "द", "n": "न", "p": "प",
      "b": "ब", "m": "म", "y": "य", "r": "र", "l": "ल", "v": "व", "w": "व", "s": "स", "h": "ह", "f": "फ", "z": "झ",
      "q": "क", "x": "क्स"}
_HALANT, _ANUSVARA = "्", "ं"


def _parts(word):
    """The word as [("c", consonant) | ("v", vowel)], longest spellings first (chh before ch before c)."""
    out, i = [], 0
    while i < len(word):
        for size in (3, 2, 1):
            piece = word[i:i + size]
            if piece in _C and len(piece) == size:
                out.append(("c", piece))
                break
            if piece in _V and len(piece) == size:
                out.append(("v", piece))
                break
        else:
            return None  # a letter the rules don't know: leave the word as typed
        i += size
    return out


def translit_local(word):
    """A name written in Marathi letters by rules (Shruti → श्रुती, Niranjan → निरंजन, Kamdhenu → कामधेनु). Only
    a stand-in when Google Input Tools can't be reached: shown on that page, never saved."""
    parts = _parts(word.lower())
    if not parts:
        return word
    out = []
    for i, (kind, p) in enumerate(parts):
        nxt = parts[i + 1] if i + 1 < len(parts) else None
        last = nxt is None
        if kind == "v":
            prev = parts[i - 1] if i else None
            if prev is None or prev[0] == "v":
                out.append(_V_START[p])
            elif last and p == "a":
                out.append("ा")  # Radha, Ganga: a final a is long
            elif last and p == "i":
                out.append("ी")  # Shruti, Gauri
            else:
                out.append(_V[p])
            continue
        # a consonant
        if p in ("n", "m") and nxt and nxt[0] == "c" and i and parts[i - 1][0] == "v":
            if p == "m" and parts[i - 1][1] == "a" and nxt[1] not in ("b", "p", "bh", "ph"):
                if out and out[-1] == "":  # the short a just written becomes long: Kam-dhenu, Ram-das
                    out[-1] = "ा"
                out.append(_C["m"])
                continue
            out.append(_ANUSVARA)  # Niranjan, Sundar, Ganga: n or m before a consonant
            continue
        out.append(_C[p])
        if nxt and nxt[0] == "c":
            out.append(_HALANT)  # a cluster: Shruti's shr, Krishna's shn
    return "".join(out)


INPUT_TOOLS = "https://inputtools.google.com/request"


def transliterate(words, timeout=4, workers=6):
    """{word: Marathi letters} from Google Input Tools, for the words that came back within `timeout` seconds."""
    import requests

    def one(w):
        r = requests.get(INPUT_TOOLS, params={"text": w, "itc": "mr-t-i0-und", "num": 1, "cp": 0, "cs": 1,
                                              "ie": "utf-8", "oe": "utf-8"}, timeout=timeout)
        data = r.json()
        if data[0] != "SUCCESS" or not data[1][0][1]:
            raise RuntimeError("Google Input Tools gave no answer")
        return data[1][0][1][0]

    pool = ThreadPoolExecutor(max_workers=workers)
    jobs = {pool.submit(one, w): w for w in words if w and len(w) <= 60}
    done, _ = wait(jobs, timeout=timeout + 1)
    pool.shutdown(wait=False, cancel_futures=True)
    return {jobs[f]: f.result() for f in done if f.exception() is None and DEVANAGARI.search(f.result() or "")}


MYMEMORY_LANGS = {"mr": "mr-IN"}
MAX_SOURCE = 500  # MyMemory takes up to 500 characters per text; longer notes stay in English


def machine_translate(texts, lang="mr", email=None, timeout=12, workers=6):
    """Translate English texts typed by people (names, notes, products) with the free MyMemory service.

    Uses the deep-translator library, several texts at a time. Returns {text: translation} for the
    texts that came back within `timeout` seconds; the rest are left out and can be tried again later.
    `email` raises MyMemory's free limit from 5,000 to 50,000 characters a day.
    """
    def one(text):
        # a translator per text: deep-translator keeps the request parameters on the object
        out = MyMemoryTranslator(source="en-GB", target=MYMEMORY_LANGS[lang], email=email).translate(text)
        if not out or "MYMEMORY WARNING" in out.upper():  # the daily limit notice comes back as the "translation"
            raise RuntimeError("MyMemory gave no translation")
        return html.unescape(out).strip()

    pool = ThreadPoolExecutor(max_workers=workers)
    jobs = {pool.submit(one, t): t for t in texts if t.strip() and len(t) <= MAX_SOURCE}
    done, _ = wait(jobs, timeout=timeout)
    pool.shutdown(wait=False, cancel_futures=True)  # requests have no timeout of their own; don't wait for them
    return {jobs[f]: f.result() for f in done if f.exception() is None}


def plural(n, one, many, lang, shown=None, **kw):
    """A count in the visitor's language: `one` ("{n} animal") for 1, else `many` ("{n} animals"), each with its
    own Marathi. `shown`: n as written on the page ("1,200"), when it is not just the number."""
    return translate(one if n == 1 else many, lang, n=n if shown is None else shown, **kw)


def translate(text, lang, **kw):
    """`text` in `lang`. A "|context" ending tells apart one English word with two Marathi meanings
    ("Milking" the task is दोहन, "Milking|cow" the cow in milk is दुभती); English shows the part before it."""
    if text in MR:  # only our own texts carry a context; anything else is shown as given
        text = MR[text] if lang == "mr" else text.split("|", 1)[0]
    return text.format(**kw) if kw else text


# Marathi says the part of the day instead of AM / PM: पहाटे 4:07, सकाळी 10:48, दुपारी 2:15, सायंकाळी 6:30, रात्री 11:00
DAY_PARTS_MR = [(3, "रात्री"), (6, "पहाटे"), (12, "सकाळी"), (16, "दुपारी"), (20, "सायंकाळी"), (24, "रात्री")]


def clock_text(t, lang):
    """A time of day on the 12-hour clock: 6:05 AM, 12:30 PM, 12:15 AM; in Marathi सकाळी 6:05, दुपारी 12:30, रात्री 12:15."""
    hm = f"{t.hour % 12 or 12}:{t.minute:02d}"
    if lang == "mr":
        return f"{next(word for end, word in DAY_PARTS_MR if t.hour < end)} {hm}"
    return f"{hm} {'AM' if t.hour < 12 else 'PM'}"


def date_text(d, fmt, lang):
    """strftime, with Marathi month (%b) and weekday (%a) names when lang is mr."""
    if lang != "mr":
        return d.strftime(fmt)
    return (d.strftime(fmt.replace("%b", "{b}").replace("%a", "{a}"))
            .replace("{b}", MONTHS_MR[d.month - 1]).replace("{a}", WEEKDAYS_MR[d.weekday()]))
