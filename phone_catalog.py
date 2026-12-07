"""Curated smartphone model directory; not a live inventory or price feed."""
PHONE_BRANDS = [
{"name":"Apple iPhone","slug":"apple","mark":"A","series":[
("iPhone 18",["iPhone 18","iPhone 18 Pro","iPhone 18 Pro Max"]),
("iPhone 17",["iPhone 17","iPhone 17 Pro","iPhone 17 Pro Max","iPhone 17 Air"]),
("iPhone 16",["iPhone 16","iPhone 16 Plus","iPhone 16 Pro","iPhone 16 Pro Max"]),
("iPhone 15",["iPhone 15","iPhone 15 Plus","iPhone 15 Pro","iPhone 15 Pro Max"]),
("iPhone 14 and earlier",["iPhone 14","iPhone 14 Plus","iPhone 14 Pro","iPhone 14 Pro Max","iPhone 13","iPhone 13 mini","iPhone 13 Pro","iPhone 13 Pro Max","iPhone 12","iPhone 12 mini","iPhone 12 Pro","iPhone 12 Pro Max","iPhone 11","iPhone 11 Pro","iPhone 11 Pro Max","iPhone SE (3rd generation)"])]},
{"name":"Samsung Galaxy","slug":"samsung","mark":"S","series":[
("Galaxy S",["Galaxy S26","Galaxy S26+","Galaxy S26 Ultra","Galaxy S25","Galaxy S25+","Galaxy S25 Ultra","Galaxy S25 FE","Galaxy S24","Galaxy S24+","Galaxy S24 Ultra","Galaxy S23","Galaxy S23+","Galaxy S23 Ultra"]),
("Galaxy Z Fold",["Galaxy Z Fold8","Galaxy Z Fold7","Galaxy Z Fold6","Galaxy Z Fold5","Galaxy Z Fold4"]),
("Galaxy Z Flip",["Galaxy Z Flip8","Galaxy Z Flip7","Galaxy Z Flip6","Galaxy Z Flip5","Galaxy Z Flip4"]),
("Galaxy A",["Galaxy A57","Galaxy A56","Galaxy A55","Galaxy A37","Galaxy A36","Galaxy A35","Galaxy A27","Galaxy A26","Galaxy A25","Galaxy A17","Galaxy A16","Galaxy A15"]),
("Galaxy M",["Galaxy M56","Galaxy M55","Galaxy M35","Galaxy M15"])]},
{"name":"Xiaomi / Redmi / POCO","slug":"xiaomi","mark":"X","series":[
("Xiaomi",["Xiaomi 17 Ultra","Xiaomi 17 Pro","Xiaomi 17","Xiaomi 15 Ultra","Xiaomi 15","Xiaomi 14 Ultra","Xiaomi 14"]),
("Redmi Note",["Redmi Note 16 Pro+","Redmi Note 16 Pro","Redmi Note 16","Redmi Note 15 Pro+","Redmi Note 15 Pro","Redmi Note 15","Redmi Note 14 Pro+","Redmi Note 14 Pro","Redmi Note 14"]),
("Redmi",["Redmi 15C","Redmi 15","Redmi 14C","Redmi 13"]),
("POCO",["POCO F8 Ultra","POCO F8 Pro","POCO F7 Ultra","POCO F7 Pro","POCO F7","POCO X8 Pro","POCO X7 Pro","POCO X7","POCO M7 Pro","POCO C75"])]},
{"name":"Vivo / iQOO","slug":"vivo","mark":"V","series":[
("X Series",["Vivo X300 Ultra","Vivo X300 Pro","Vivo X300","Vivo X200 Ultra","Vivo X200 Pro","Vivo X200"]),
("V Series",["Vivo V80","Vivo V70","Vivo V60","Vivo V50","Vivo V40"]),
("Y Series",["Vivo Y500","Vivo Y300","Vivo Y200","Vivo Y100"]),
("iQOO",["iQOO 15","iQOO 13","iQOO Neo 10","iQOO Z10"])]},
{"name":"OPPO","slug":"oppo","mark":"O","series":[
("Find X",["OPPO Find X10 Pro","OPPO Find X10","OPPO Find X9 Ultra","OPPO Find X9 Pro","OPPO Find X9","OPPO Find X8 Pro","OPPO Find X8"]),
("Reno",["OPPO Reno16 Pro","OPPO Reno16","OPPO Reno15 Pro","OPPO Reno15","OPPO Reno14 Pro","OPPO Reno14"]),
("A Series",["OPPO A7 Pro","OPPO A6 Pro","OPPO A5 Pro","OPPO A5"])]},
{"name":"OnePlus","slug":"oneplus","mark":"1+","series":[
("Number Series",["OnePlus 15","OnePlus 13","OnePlus 13R","OnePlus 12","OnePlus 12R"]),
("Nord",["OnePlus Nord 6","OnePlus Nord 5","OnePlus Nord 4","OnePlus Nord CE5","OnePlus Nord CE4"])]},
{"name":"Google Pixel","slug":"google","mark":"G","series":[
("Pixel",["Pixel 11 Pro XL","Pixel 11 Pro","Pixel 11","Pixel 10 Pro XL","Pixel 10 Pro","Pixel 10","Pixel 10a","Pixel 9 Pro XL","Pixel 9 Pro","Pixel 9","Pixel 9a","Pixel 8 Pro","Pixel 8"])]},
{"name":"Realme","slug":"realme","mark":"R","series":[
("Number Series",["realme 16 Pro+","realme 16 Pro","realme 16","realme 15 Pro","realme 15","realme 14 Pro+","realme 14 Pro","realme 14"]),
("GT / Narzo / C",["realme GT 8 Pro","realme GT 7 Pro","realme GT 7","realme Narzo 80 Pro","realme Narzo 70","realme C75","realme C65"])]},
{"name":"Motorola","slug":"motorola","mark":"M","series":[
("Edge",["Motorola Edge 70 Pro","Motorola Edge 70 Fusion","Motorola Edge 70","Motorola Edge 60 Pro","Motorola Edge 60"]),
("Razr / Moto G",["Motorola Razr 70 Ultra","Motorola Razr 60 Ultra","Motorola Razr 60","Moto G77","Moto G67","Moto G56","Moto G Power"])]},
{"name":"HONOR","slug":"honor","mark":"H","series":[
("Magic",["HONOR Magic8 Pro","HONOR Magic8","HONOR Magic7 Pro","HONOR Magic7"]),
("X Series",["HONOR X9e Pro","HONOR X9c","HONOR X8c","HONOR X7c"])]},
{"name":"Huawei","slug":"huawei","mark":"H","series":[
("Pura / Mate",["Huawei Pura 80 Ultra","Huawei Pura 80 Pro","Huawei Pura 80","Huawei Mate 80 Pro Max","Huawei Mate 80 Pro","Huawei Mate 80"]),
("nova",["Huawei nova 14 Pro","Huawei nova 14","Huawei nova 13"])]},
{"name":"Infinix","slug":"infinix","mark":"I","series":[
("NOTE",["Infinix NOTE 60 Ultra","Infinix NOTE 60 Pro","Infinix NOTE 60","Infinix NOTE 50 Pro","Infinix NOTE 50"]),
("HOT / GT / ZERO",["Infinix HOT 60 Pro+","Infinix HOT 60 Pro","Infinix HOT 60","Infinix HOT 50 Pro","Infinix GT 50 Pro","Infinix GT 30 Pro","Infinix ZERO 40","Infinix ZERO 30"])]},
{"name":"TECNO","slug":"tecno","mark":"T","series":[
("CAMON",["TECNO CAMON 50 Ultra","TECNO CAMON 50 Pro","TECNO CAMON 50","TECNO CAMON 40 Pro","TECNO CAMON 40"]),
("POVA / SPARK / PHANTOM",["TECNO POVA Curve 2","TECNO POVA 7 Pro","TECNO POVA 7","TECNO SPARK 40 Pro+","TECNO SPARK 40 Pro","TECNO SPARK 40","TECNO PHANTOM V Fold2","TECNO PHANTOM V Flip2"])]},
{"name":"Nothing / CMF","slug":"nothing","mark":"N","series":[
("Phone",["Nothing Phone (4)","Nothing Phone (3)","Nothing Phone (3a) Pro","Nothing Phone (3a)","Nothing Phone (2a) Plus","Nothing Phone (2a)"]),
("CMF",["CMF Phone 2 Pro","CMF Phone 1"])]},
{"name":"ZTE / nubia","slug":"zte","mark":"Z","series":[("nubia / RedMagic",["nubia Z80 Ultra","nubia Neo 5 Pro","nubia V80 Pro","RedMagic 11 Pro","RedMagic 10 Pro"])]},
{"name":"itel","slug":"itel","mark":"i","series":[("itel",["itel Power 80","itel City 200","itel A200 Plus","itel S25 Ultra"])]},
{"name":"Nokia / HMD","slug":"nokia","mark":"N","series":[("HMD / Nokia",["HMD Skyline","HMD Fusion","HMD Pulse Pro","Nokia G42","Nokia C32"])]},
{"name":"Sony Xperia","slug":"sony","mark":"X","series":[("Xperia",["Xperia 1 VII","Xperia 10 VII","Xperia 1 VI","Xperia 10 VI"])]}
]
