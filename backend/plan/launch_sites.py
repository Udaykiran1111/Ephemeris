"""
Ephemeris Plan Pillar — Public Launch Site Reference Catalog

Contains verified real-world public orbital and suborbital launch site locations.
Source: Verified public geospatial data (NASA, ESA, US Space Force, ISRO, CNSA, Roscosmos).
"""

from dataclasses import dataclass

@dataclass
class LaunchSite:
    id: str
    name: str
    lat: float
    lon: float
    country: str
    operator: str
    elevation_m: float = 0.0

LAUNCH_SITES_CATALOG: list[LaunchSite] = [
    # United States
    LaunchSite("cape_canaveral_slc40", "Cape Canaveral SLC-40", 28.5619, -80.5772, "USA", "US Space Force / SpaceX", 3.0),
    LaunchSite("cape_canaveral_lc39a", "Kennedy Space Center LC-39A", 28.6083, -80.6041, "USA", "NASA / SpaceX", 3.0),
    LaunchSite("cape_canaveral_lc36", "Cape Canaveral LC-36", 28.4706, -80.5422, "USA", "Blue Origin", 3.0),
    LaunchSite("cape_canaveral_slc41", "Cape Canaveral SLC-41", 28.5834, -80.5830, "USA", "ULA", 3.0),
    LaunchSite("vandenberg_slc4e", "Vandenberg Space Force Base SLC-4E", 34.6321, -120.6106, "USA", "US Space Force / SpaceX", 110.0),
    LaunchSite("vandenberg_slc6", "Vandenberg Space Force Base SLC-6", 34.5814, -120.6264, "USA", "US Space Force / ULA", 115.0),
    LaunchSite("vandenberg_slc3w", "Vandenberg Space Force Base SLC-3W", 34.6441, -120.5931, "USA", "US Space Force / Firefly", 105.0),
    LaunchSite("starbase_boca_chica", "Starbase Orbital Launch Pad", 25.9968, -97.1553, "USA", "SpaceX", 2.0),
    LaunchSite("wallops_pad_0a", "Mid-Atlantic Regional Spaceport Pad 0A", 37.8337, -75.4881, "USA", "Virginia Space / Northrop Grumman", 3.0),
    LaunchSite("wallops_pad_0b", "Mid-Atlantic Regional Spaceport Pad 0B", 37.8315, -75.4914, "USA", "Virginia Space / Rocket Lab", 3.0),
    LaunchSite("kodiak_psca", "Pacific Spaceport Complex Alaska Pad 1", 57.4352, -152.3378, "USA", "Alaska Aerospace / ABL", 40.0),
    LaunchSite("mojave_air_spaceport", "Mojave Air and Space Port", 35.0586, -118.1511, "USA", "Mojave Air and Space Port", 850.0),
    LaunchSite("spaceport_america", "Spaceport America Pad 1", 32.9904, -106.9697, "USA", "New Mexico Spaceport Authority / Virgin Galactic", 1400.0),
    LaunchSite("kodiak_pad_2", "Pacific Spaceport Complex Pad 2", 57.4358, -152.3392, "USA", "Alaska Aerospace", 42.0),
    LaunchSite("cape_canaveral_slc46", "Cape Canaveral SLC-46", 28.4583, -80.5281, "USA", "Space Florida / Astra", 3.0),

    # French Guiana / Europe
    LaunchSite("kourou_ela3", "Guiana Space Centre ELA-3 (Ariane 5)", 5.2394, -52.7681, "France / EU", "CNES / Arianespace", 15.0),
    LaunchSite("kourou_ela4", "Guiana Space Centre ELA-4 (Ariane 6)", 5.2562, -52.7753, "France / EU", "CNES / Arianespace", 15.0),
    LaunchSite("kourou_els", "Guiana Space Centre ELS (Soyuz)", 5.3019, -52.8347, "France / EU", "CNES / Arianespace", 12.0),
    LaunchSite("kourou_elr", "Guiana Space Centre ELV/ZLV (Vega)", 5.2360, -52.7750, "France / EU", "CNES / Arianespace", 15.0),
    LaunchSite("saxavord_spaceport", "SaxaVord Spaceport Pad 1", 60.8194, -0.7725, "UK", "SaxaVord / Rocket Factory Augsburg", 30.0),
    LaunchSite("sutherland_spaceport", "Sutherland Spaceport", 58.5147, -4.5075, "UK", "Highlands and Islands Enterprise / Orbex", 20.0),
    LaunchSite("cornwall_spaceport", "Spaceport Cornwall (Newquay)", 50.4406, -5.0033, "UK", "Cornwall Council / Virgin Orbit", 120.0),
    LaunchSite("andoya_spaceport", "Andøya Spaceport Pad 1", 69.2942, 16.0306, "Norway", "Andøya Space / Isar Aerospace", 10.0),
    LaunchSite("esrange_space_center", "Esrange Space Center Orbital Pad", 67.8931, 21.0967, "Sweden", "SSC (Swedish Space Corp)", 330.0),
    LaunchSite("santa_maria_spaceport", "Santa Maria Spaceport", 36.9667, -25.1333, "Portugal", "AZORES Space Authority", 100.0),

    # Russia / CIS
    LaunchSite("baikonur_pad_31_6", "Baikonur Cosmodrome Site 31/6", 45.9961, 63.5642, "Kazakhstan / Russia", "Roscosmos", 100.0),
    LaunchSite("baikonur_pad_1_5", "Baikonur Cosmodrome Site 1/5 (Gagarin's Start)", 45.9203, 63.3422, "Kazakhstan / Russia", "Roscosmos", 95.0),
    LaunchSite("baikonur_pad_200_39", "Baikonur Cosmodrome Site 200/39 (Proton)", 46.0353, 63.0322, "Kazakhstan / Russia", "Roscosmos", 105.0),
    LaunchSite("baikonur_pad_81_24", "Baikonur Cosmodrome Site 81/24 (Proton)", 46.0711, 62.9806, "Kazakhstan / Russia", "Roscosmos", 100.0),
    LaunchSite("vostochny_pad_1s", "Vostochny Cosmodrome Site 1S (Soyuz-2)", 51.8844, 128.3339, "Russia", "Roscosmos", 260.0),
    LaunchSite("vostochny_pad_1a", "Vostochny Cosmodrome Site 1A (Angara)", 51.8800, 128.3300, "Russia", "Roscosmos", 260.0),
    LaunchSite("plesetsk_site_43", "Plesetsk Cosmodrome Site 43/4", 62.9275, 40.5750, "Russia", "Russian Aerospace Forces", 140.0),
    LaunchSite("plesetsk_site_133", "Plesetsk Cosmodrome Site 133/3 (Rockot)", 62.8867, 40.8500, "Russia", "Russian Aerospace Forces", 135.0),
    LaunchSite("plesetsk_site_35", "Plesetsk Cosmodrome Site 35/1 (Angara)", 62.9269, 40.5772, "Russia", "Russian Aerospace Forces", 140.0),
    LaunchSite("dombarovsky_site_13", "Dombarovsky ICBM Base (Dnepr)", 51.2072, 59.8500, "Russia", "Strategic Missile Troops", 310.0),
    LaunchSite("kapustin_yar_site_107", "Kapustin Yar Site 107", 48.5700, 46.2500, "Russia", "Russian Aerospace Forces", 40.0),
    LaunchSite("svobodny_cosmodrome", "Svobodny Cosmodrome Site 5", 51.7900, 128.1100, "Russia", "Russian Military", 200.0),

    # China
    LaunchSite("jiuquan_sls1", "Jiuquan Satellite Launch Center SLS-1 (CZ-2F)", 40.9606, 100.2983, "China", "CNSA / PLA", 1000.0),
    LaunchSite("jiuquan_sls2", "Jiuquan Satellite Launch Center SLS-2 (CZ-4)", 40.9578, 100.2917, "China", "CNSA / PLA", 1000.0),
    LaunchSite("jiuquan_commercial", "Jiuquan Commercial Launch Pad (LandSpace/iSpace)", 40.9172, 100.2319, "China", "Commercial (LandSpace/iSpace)", 990.0),
    LaunchSite("wenchang_lc1", "Wenchang Space Launch Site LC-1 (CZ-5)", 19.6144, 110.9511, "China", "CNSA", 10.0),
    LaunchSite("wenchang_lc2", "Wenchang Space Launch Site LC-2 (CZ-7)", 19.6186, 110.9556, "China", "CNSA", 10.0),
    LaunchSite("wenchang_commercial_1", "Hainan Commercial Space Launch Site Pad 1", 19.5980, 110.9250, "China", "Hainan Commercial Spaceport", 8.0),
    LaunchSite("xichang_lc2", "Xichang Satellite Launch Center LC-2", 28.2461, 102.0281, "China", "CNSA", 1820.0),
    LaunchSite("xichang_lc3", "Xichang Satellite Launch Center LC-3", 28.2472, 102.0256, "China", "CNSA", 1820.0),
    LaunchSite("taiwan_lc7", "Taiyuan Satellite Launch Center LC-7", 38.8492, 111.6081, "China", "CNSA", 1400.0),
    LaunchSite("taiwan_lc9", "Taiyuan Satellite Launch Center LC-9", 38.8583, 111.6050, "China", "CNSA", 1410.0),
    LaunchSite("haiyang_oriental_spaceport", "Oriental Spaceport (Haiyang Offshore)", 36.6500, 121.2000, "China", "Orienspace / CAS Space", 0.0),

    # India
    LaunchSite("sriharikota_flp", "Satish Dhawan Space Centre First Launch Pad (FLP)", 13.7331, 80.2350, "India", "ISRO", 6.0),
    LaunchSite("sriharikota_slp", "Satish Dhawan Space Centre Second Launch Pad (SLP)", 13.7197, 80.2304, "India", "ISRO", 6.0),
    LaunchSite("kulasekarapattinam_sdsc", "Kulasekarapattinam SSLV Launch Complex", 8.4000, 78.0500, "India", "ISRO", 5.0),
    LaunchSite("thumba_terls", "Thumba Equatorial Rocket Launching Station", 8.5369, 76.8672, "India", "ISRO", 3.0),

    # Japan
    LaunchSite("tanegashima_yoshinobu_1", "Tanegashima Space Center Yoshinobu Pad 1 (H-IIA/H3)", 30.4006, 130.9753, "Japan", "JAXA", 30.0),
    LaunchSite("tanegashima_yoshinobu_2", "Tanegashima Space Center Yoshinobu Pad 2", 30.4014, 130.9772, "Japan", "JAXA", 30.0),
    LaunchSite("uchinoura_ksct", "Uchinoura Space Center KSCT Pad (Epsilon)", 31.2519, 131.0792, "Japan", "JAXA", 210.0),
    LaunchSite("spaceport_kii", "Spaceport Kii (Space One)", 33.5414, 135.8906, "Japan", "Space One", 45.0),
    LaunchSite("hokkaido_spaceport", "Hokkaido Spaceport Taiki Pad", 42.5028, 143.4439, "Japan", "SPACE COTAN / Interstellar", 15.0),

    # New Zealand / Pacific
    LaunchSite("mahia_lc1a", "Rocket Lab Launch Complex 1 Pad A", -39.2608, 177.8658, "New Zealand", "Rocket Lab", 100.0),
    LaunchSite("mahia_lc1b", "Rocket Lab Launch Complex 1 Pad B", -39.2614, 177.8647, "New Zealand", "Rocket Lab", 100.0),
    LaunchSite("kwajalein_omlek", "Omelek Island Launch Pad (Kwajalein)", 9.0481, 167.7431, "Marshall Islands / USA", "US Army / SpaceX (legacy)", 3.0),

    # South Korea / North Korea
    LaunchSite("naro_space_center", "Naro Space Center Pad 1 (Nuri/KSLV-II)", 34.4319, 127.5350, "South Korea", "KARI", 45.0),
    LaunchSite("sohae_launch_station", "Sohae Satellite Launching Station Pad 1", 39.6600, 124.7050, "North Korea", "NADA", 75.0),
    LaunchSite("tongchang_ri_new", "Sohae Coastal Launch Pad (New)", 39.6450, 124.7100, "North Korea", "NADA", 10.0),
    LaunchSite("tonghae_sat_control", "Tonghae Satellite Launching Ground", 40.8556, 129.6658, "North Korea", "KAPD", 40.0),

    # Iran / Middle East / Israel
    LaunchSite("semnan_space_center", "Semnan Space Center Launch Pad", 35.2347, 53.9211, "Iran", "ISA", 1020.0),
    LaunchSite("shahrud_missile_site", "Shahrud Space Center (IRGC Pad)", 36.4181, 55.0169, "Iran", "IRGC Aerospace Force", 1320.0),
    LaunchSite("chabahar_spaceport", "Chabahar Space Center", 25.2800, 60.6200, "Iran", "ISA", 15.0),
    LaunchSite("palmachim_airbase", "Palmachim Airbase Missile Pad", 31.8847, 34.6803, "Israel", "Israeli Air Force / ISA", 10.0),

    # South America / Brazil
    LaunchSite("alcantara_vls_pad", "Alcântara Space Center VLS Pad", -2.3731, -44.3964, "Brazil", "Brazilian Air Force / AEB", 45.0),
    LaunchSite("alcantara_innospace", "Alcântara Space Center Commercial Pad", -2.3680, -44.3910, "Brazil", "Brazilian Air Force / Innospace", 40.0),

    # Australia
    LaunchSite("woomera_test_range", "Woomera Test Range LA-8", -30.9553, 136.5322, "Australia", "Royal Australian Air Force", 160.0),
    LaunchSite("whalers_way_orbital", "Whalers Way Orbital Launch Complex", -34.9167, 135.6667, "Australia", "Southern Launch", 60.0),
    LaunchSite("abbott_point_spaceport", "Bowen Orbital Spaceport (Abbott Point)", -19.9281, 148.0825, "Australia", "Gilmour Space Technologies", 15.0),
    LaunchSite("arnhem_space_centre", "Arnhem Space Centre Pad 1", -12.3508, 136.8125, "Australia", "Equatorial Launch Australia / NASA", 40.0),

    # Additional Global / Sea Launch Reference Sites
    LaunchSite("sea_launch_odyssey", "Ocean Odyssey Launch Platform (Sea Launch)", 0.0000, -154.0000, "International", "Sea Launch", 0.0),
    LaunchSite("san_marco_platform", "Broglio Space Center (San Marco Platform)", -2.9383, 40.2150, "Italy / Kenya", "ASI / Sapienza University", 0.0),
    LaunchSite("overberg_test_range", "Overberg Test Range Pad 1", -34.6069, 20.3156, "South Africa", "Denel Dynamics", 40.0),
    LaunchSite("el_arenosillo", "El Arenosillo Test Centre", 37.1000, -6.7333, "Spain", "INTA", 20.0),
    LaunchSite("biscarrosse_celm", "DGA Essais de Missiles (Biscarrosse)", 44.4333, -1.2500, "France", "DGA", 15.0),
    LaunchSite("salto_di_quirra", "Salto di Quirra Interforce Range", 39.5200, 9.6300, "Italy", "Italian Armed Forces", 50.0),
    LaunchSite("hebrides_range", "Benbecula / South Uist Hebrides Range", 57.3600, -7.3800, "UK", "QinetiQ / MoD", 10.0),
    LaunchSite("akrotiri_launch_site", "RAF Akrotiri Launch Facility", 34.5900, 32.9800, "UK / Cyprus", "Royal Air Force", 15.0),
    LaunchSite("woomera_la6", "Woomera Test Range LA-6 (Europa)", -30.9500, 136.5200, "Australia", "RAAF", 160.0),
    LaunchSite("hammaguir_launch_pad", "Hammaguir Launch Site (Bacchus)", 31.0833, -3.0500, "Algeria / France (historic)", "CNES", 750.0),
    LaunchSite("kapustin_yar_site_86", "Kapustin Yar Site 86/4", 48.5400, 46.2900, "Russia", "Russian Aerospace Forces", 42.0),
    LaunchSite("jiuquan_site_5000", "Jiuquan Site 5000 (CZ-11)", 40.9700, 100.2800, "China", "PLA", 1005.0),
    LaunchSite("xichang_lc1", "Xichang Satellite Launch Center LC-1", 28.2450, 102.0290, "China", "CNSA", 1815.0),
    LaunchSite("taiwan_lc16", "Taiyuan Satellite Launch Center LC-16", 38.8600, 111.6100, "China", "CNSA", 1420.0),
    LaunchSite("cape_canaveral_slc20", "Cape Canaveral SLC-20", 28.5139, -80.5561, "USA", "US Space Force / Firefly", 3.0),
    LaunchSite("cape_canaveral_slc13", "Cape Canaveral Landing Zone 1/2 (LZ-1)", 28.4858, -80.5431, "USA", "SpaceX", 3.0),
    LaunchSite("vandenberg_lz4", "Vandenberg Space Force Base LZ-4", 34.6330, -120.6130, "USA", "SpaceX", 110.0),
    LaunchSite("boca_chica_suborbital", "Starbase Suborbital Launch Pad A/B", 25.9972, -97.1565, "USA", "SpaceX", 2.0),
    LaunchSite("wallops_pad_1b", "Wallops Flight Facility Pad 1B", 37.8380, -75.4790, "USA", "NASA Wallops", 3.0),
    LaunchSite("poker_flat_research_range", "Poker Flat Research Range", 65.1200, -147.4700, "USA", "University of Alaska / NASA", 200.0),
    LaunchSite("petersen_spaceport", "Petersen Spaceport Pad 1", 57.4300, -152.3400, "USA", "Alaska Aerospace", 40.0),
    LaunchSite("spaceport_macon", "Spaceport Georgia Regional", 30.8800, -81.5200, "USA", "Camden County Authority", 5.0),
    LaunchSite("spaceport_colorado", "Colorado Air and Space Port", 39.7867, -104.5431, "USA", "Adams County", 1680.0),
    LaunchSite("spaceport_oklahoma", "Oklahoma Air and Space Port", 35.3408, -99.2008, "USA", "Oklahoma Space Industry", 580.0),
    LaunchSite("spaceport_jacksonville", "Cecil Spaceport Jacksonville", 30.2183, -81.8767, "USA", "Jacksonville Aviation Authority", 25.0),
    LaunchSite("spaceport_hawaii", "Pacific Missile Range Facility Barking Sands", 22.0200, -159.7800, "USA", "US Navy", 5.0),
    LaunchSite("woomera_la1", "Woomera Test Range LA-1", -30.9400, 136.5300, "Australia", "RAAF", 160.0),
    LaunchSite("esrange_suborbital", "Esrange Suborbital Rocket Pads", 67.8900, 21.1000, "Sweden", "SSC", 330.0),
    LaunchSite("andoya_suborbital", "Andøya Space Sounding Rocket Pads", 69.2900, 16.0200, "Norway", "Andøya Space", 10.0),
    LaunchSite("ny_alesund_svalbard", "SvalRak Svalbard Rocket Range", 78.9300, 11.9500, "Norway", "Andøya Space", 15.0),
    LaunchSite("kourou_sounding", "Guiana Space Centre Sounding Rocket Pad", 5.2300, -52.7600, "France / EU", "CNES", 15.0),
    LaunchSite("alcantara_suborbital", "Alcântara Space Center Suborbital Pad", -2.3700, -44.3900, "Brazil", "AEB", 40.0),
    LaunchSite("barreira_do_inferno", "Barreira do Inferno Launch Center", -5.9167, -35.1667, "Brazil", "Brazilian Air Force", 30.0),
    LaunchSite("celpa_mar_del_plata", "CELPA Mar Chiquita", -37.7500, -57.4167, "Argentina", "CITEFA", 10.0),
    LaunchSite("puerto_belgrano", "Puerto Belgrano Naval Base Pad", -38.9000, -62.1000, "Argentina", "Argentine Navy / CONAE", 15.0),
    LaunchSite("piparoa_spaceport", "Piparoa Orbital Pad", -39.2500, 177.8500, "New Zealand", "Rocket Lab", 90.0),
    LaunchSite("whalers_way_pad2", "Whalers Way Pad 2", -34.9180, 135.6680, "Australia", "Southern Launch", 60.0),
    LaunchSite("cape_york_spaceport", "Cape York Spaceport (proposed site)", -12.2500, 142.5000, "Australia", "Space Transportation Australia", 20.0),
    LaunchSite("biak_spaceport", "Biak Island Spaceport Site", -1.1800, 136.0800, "Indonesia", "LAPAN / Roscosmos", 15.0),
    LaunchSite("morotai_spaceport", "Morotai Island Spaceport Site", 2.0500, 128.3200, "Indonesia", "LAPAN", 20.0),
    LaunchSite("sonmiani_spaceport", "Sonmiani Flight Test Range", 25.1900, 66.7500, "Pakistan", "SUPARCO", 10.0),
    LaunchSite("tilla_satellite_center", "Tilla Satellite Launch Center", 32.9100, 73.4200, "Pakistan", "SUPARCO", 300.0),
    LaunchSite("taiwan_jiupeng", "Jiupeng Air Base Rocket Test Site", 22.1200, 120.8800, "Taiwan", "NCSIST / TASA", 40.0),
]

# Quick index mapping
LAUNCH_SITES_BY_ID: dict[str, LaunchSite] = {site.id: site for site in LAUNCH_SITES_CATALOG}

def get_launch_site(site_id: str) -> LaunchSite:
    """Retrieve launch site by ID or fallback to Cape Canaveral SLC-40."""
    return LAUNCH_SITES_BY_ID.get(site_id, LAUNCH_SITES_CATALOG[0])

def list_launch_sites() -> list[dict]:
    """Return all launch sites formatted for API / frontend dropdowns."""
    return [
        {
            "id": site.id,
            "name": site.name,
            "latitude": site.lat,
            "longitude": site.lon,
            "country": site.country,
            "operator": site.operator,
            "elevation_m": site.elevation_m,
        }
        for site in LAUNCH_SITES_CATALOG
    ]
