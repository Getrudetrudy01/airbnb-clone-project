"""Openly licensed photos for the demo listings, shipped with the app as static files.

Found through Openverse (openverse.org) and limited to licences that allow reuse and editing
(CC0, public domain, CC BY). Each file is resized and re-encoded, with metadata stripped, into
static/properties/demo/: NAME.jpg (1600px wide, for the stay page) and NAME.card.jpg (720px,
for listing cards). Credits are shown under the stay page's gallery and in docs/photo-credits.md.
"""

from dataclasses import dataclass

STATIC_DIR = "properties/demo"


@dataclass(frozen=True)
class DemoPhoto:
    file: str  # e.g. "kyoto-1.jpg", in static/properties/demo/
    caption: str  # Describes the photo; used as its alt text.
    title: str  # The original work's title, for the credit.
    author: str
    license: str  # e.g. "CC BY 2.0"
    license_url: str
    source_url: str  # The photo's page on its original site.

    @property
    def static_path(self):
        return f"{STATIC_DIR}/{self.file}"


# Listing title (from seed_demo.LISTINGS) -> its photos, cover first.
DEMO_PHOTOS: dict[str, list[DemoPhoto]] = {
    "Tiled flat above the tram line": [
        DemoPhoto(
            file="lisbon-graca-1.jpg",
            caption="Green-tiled facade with wrought-iron balconies",
            title="Tiles house in Lisbon / Casa com azulejos na zona alta de Lisboa",
            author="bruxonama",
            license="CC0 1.0",
            license_url="https://creativecommons.org/publicdomain/zero/1.0/",
            source_url="https://wordpress.org/photos/photo/71562f6292/",
        ),
        DemoPhoto(
            file="lisbon-graca-2.jpg",
            caption="Balcony with geraniums looking over Lisbon's rooftops",
            title="",
            author="rawpixel.com",
            license="CC0 1.0",
            license_url="https://creativecommons.org/publicdomain/zero/1.0/",
            source_url="https://www.rawpixel.com/image/5957095/free-public-domain-cc0-photo",
        ),
        DemoPhoto(
            file="lisbon-graca-3.jpg",
            caption="Azulejo tile magnets in a Lisbon shop",
            title="Lisbon tiles magnets in a souvenir shop – Ímanes de azulejos de Lisboa numa loja de lembranças",
            author="Marco Almeida",
            license="CC0 1.0",
            license_url="https://creativecommons.org/publicdomain/zero/1.0/",
            source_url="https://wordpress.org/photos/photo/4636317663/",
        ),
    ],
    "Garden cottage in Kilimani": [
        DemoPhoto(
            file="nairobi-kilimani-1.jpg",
            caption="Bright cottage bedroom with twin beds and a garden door",
            title="",
            author="rawpixel.com",
            license="CC0 1.0",
            license_url="https://creativecommons.org/publicdomain/zero/1.0/",
            source_url="https://www.rawpixel.com/image/5940599/free-public-domain-cc0-photo",
        ),
        DemoPhoto(
            file="nairobi-kilimani-2.jpg",
            caption="Double bed with patterned linen and a round mirror",
            title="",
            author="rawpixel.com",
            license="CC0 1.0",
            license_url="https://creativecommons.org/publicdomain/zero/1.0/",
            source_url="https://www.rawpixel.com/image/5942942/free-public-domain-cc0-photo",
        ),
        DemoPhoto(
            file="nairobi-kilimani-3.jpg",
            caption="Jacaranda blossom carpeting the ground",
            title="Carpet of purple jacaranda blossoms (5112231780)",
            author="McKay Savage from London, UK",
            license="CC BY 2.0",
            license_url="https://creativecommons.org/licenses/by/2.0/",
            source_url="https://commons.wikimedia.org/wiki/File:Carpet_of_purple_jacaranda_blossoms_(5112231780).jpg",
        ),
    ],
    "Beach house on the Nyali shore": [
        DemoPhoto(
            file="mombasa-nyali-1.jpg",
            caption="White sand and turquoise water on Nyali beach",
            title="Nyali Beach from the Reef Hotel during high tide in Mombasa, Kenya 8",
            author="CT Cooper",
            license="CC BY 3.0",
            license_url="https://creativecommons.org/licenses/by/3.0/",
            source_url="https://commons.wikimedia.org/wiki/File:Nyali_Beach_from_the_Reef_Hotel_during_high_tide_in_Mombasa,_Kenya_8.jpg",
        ),
        DemoPhoto(
            file="mombasa-nyali-2.jpg",
            caption="Palm trees behind the beach",
            title="Voyager Beach Resort from Nyali Beach, Mombasa, Kenya",
            author="CT Cooper",
            license="CC BY 3.0",
            license_url="https://creativecommons.org/licenses/by/3.0/",
            source_url="https://commons.wikimedia.org/wiki/File:Voyager_Beach_Resort_from_Nyali_Beach,_Mombasa,_Kenya.jpg",
        ),
        DemoPhoto(
            file="mombasa-nyali-3.jpg",
            caption="A wind-bent palm above the shoreline",
            title="A scenic view of the Beach in Kilifi, Kenya, featuring a windswept palm tree",
            author="Mohammed Kateregga",
            license="CC0 1.0",
            license_url="https://creativecommons.org/publicdomain/zero/1.0/",
            source_url="https://wordpress.org/photos/photo/13269c1a12/",
        ),
    ],
    "Machiya townhouse near Kamogawa": [
        DemoPhoto(
            file="kyoto-machiya-1.jpg",
            caption="Wooden machiya townhouses on a Gion street",
            title="150124 Gion Kyoto Japan01s3",
            author="663highland",
            license="CC BY 2.5",
            license_url="https://creativecommons.org/licenses/by/2.5/",
            source_url="https://commons.wikimedia.org/wiki/File:150124_Gion_Kyoto_Japan01s3.jpg",
        ),
        DemoPhoto(
            file="kyoto-machiya-2.jpg",
            caption="Tatami room with a low table and floor cushions",
            title="Japanese tatami mat room",
            author="rawpixel.com",
            license="CC0 1.0",
            license_url="https://creativecommons.org/publicdomain/zero/1.0/",
            source_url="https://www.rawpixel.com/image/6036485/photo-image-desktop-wallpaper-public-domain-wood",
        ),
        DemoPhoto(
            file="kyoto-machiya-3.jpg",
            caption="A narrow wooden passage between Kyoto houses",
            title="Higashiyama Ward, Kyoto, Kyoto Prefecture, Japan - panoramio",
            author="米田賢一",
            license="CC BY 3.0",
            license_url="https://creativecommons.org/licenses/by/3.0/",
            source_url="https://commons.wikimedia.org/wiki/File:Higashiyama_Ward,_Kyoto,_Kyoto_Prefecture,_Japan_-_panoramio.jpg",
        ),
    ],
    "Courtyard loft in Kreuzberg": [
        DemoPhoto(
            file="berlin-kreuzberg-1.jpg",
            caption="A large mural on an apartment block in Berlin",
            title="Berlin Mural Fest 2019 Smug Berlin 1v2",
            author="Singlespeedfahrer",
            license="CC0 1.0",
            license_url="https://creativecommons.org/publicdomain/zero/1.0/",
            source_url="https://commons.wikimedia.org/wiki/File:Berlin_Mural_Fest_2019_Smug_Berlin_1v2.jpg",
        ),
        DemoPhoto(
            file="berlin-kreuzberg-2.jpg",
            caption="Café tables under the trees on a Kreuzberg street",
            title="Restaurant Südblock Admiralstraße Berlin-Kreuzberg",
            author="Singlespeedfahrer",
            license="CC0 1.0",
            license_url="https://creativecommons.org/publicdomain/zero/1.0/",
            source_url="https://commons.wikimedia.org/wiki/File:Restaurant_S%C3%BCdblock_Admiralstra%C3%9Fe_Berlin-Kreuzberg.jpg",
        ),
    ],
    "Studio by the Ribeira steps": [
        DemoPhoto(
            file="porto-ribeira-1.jpg",
            caption="Ribeira's colourful riverfront houses, with a boat on the Douro",
            title="View of Porto from Marginal de Gaia, 20250605 1614 9870",
            author="Jakub Hałun",
            license="CC BY 4.0",
            license_url="https://creativecommons.org/licenses/by/4.0/",
            source_url="https://commons.wikimedia.org/wiki/File:View_of_Porto_from_Marginal_de_Gaia,_20250605_1614_9870.jpg",
        ),
        DemoPhoto(
            file="porto-ribeira-2.jpg",
            caption="Traditional rabelo boats moored on the Douro",
            title="Rabelo boats and Ribeira seen from Cais de Gaia, 20250605 1623 9879",
            author="Jakub Hałun",
            license="CC BY 4.0",
            license_url="https://creativecommons.org/licenses/by/4.0/",
            source_url="https://commons.wikimedia.org/wiki/File:Rabelo_boats_and_Ribeira_seen_from_Cais_de_Gaia,_20250605_1623_9879.jpg",
        ),
        DemoPhoto(
            file="porto-ribeira-3.jpg",
            caption="An iron mooring ring on the granite quay",
            title="Douro River, Porto, Portugal (53974708548)",
            author="flowcomm",
            license="CC BY 2.0",
            license_url="https://creativecommons.org/licenses/by/2.0/",
            source_url="https://commons.wikimedia.org/wiki/File:Douro_River,_Porto,_Portugal_(53974708548).jpg",
        ),
    ],
    "Lakeside cabin near Hallstatt": [
        DemoPhoto(
            file="hallstatt-cabin-1.jpg",
            caption="Wooden boathouse on stilts over an alpine lake",
            title="Cabin Lago di Braies reflects",
            author="rawpixel.com",
            license="CC0 1.0",
            license_url="https://creativecommons.org/publicdomain/zero/1.0/",
            source_url="https://www.rawpixel.com/image/3300194/free-photo-image-dock-architecture-boat",
        ),
        DemoPhoto(
            file="hallstatt-cabin-2.jpg",
            caption="Wood-panelled lounge with a window onto the lake",
            title="Original public domain image Wikimedia",
            author="rawpixel.com",
            license="CC0 1.0",
            license_url="https://creativecommons.org/publicdomain/zero/1.0/",
            source_url="https://www.rawpixel.com/image/3337288/free-photo-image-hotel-background-apartment",
        ),
        DemoPhoto(
            file="hallstatt-cabin-3.jpg",
            caption="Hallstatt's lakeside houses below the mountains",
            title="",
            author="rawpixel.com",
            license="CC0 1.0",
            license_url="https://creativecommons.org/publicdomain/zero/1.0/",
            source_url="https://www.rawpixel.com/image/6060342/free-public-domain-cc0-photo",
        ),
    ],
    "Quiet room in Nakameguro": [
        DemoPhoto(
            file="tokyo-nakameguro-1.jpg",
            caption="Cherry blossoms lining the Meguro River",
            title="Cherry blossom trees in bloom over a canal in Nakameguro, Tokyo, Japan.",
            author="goeyburner",
            license="CC0 1.0",
            license_url="https://creativecommons.org/publicdomain/zero/1.0/",
            source_url="https://wordpress.org/photos/photo/83665e96a0/",
        ),
        DemoPhoto(
            file="tokyo-nakameguro-2.jpg",
            caption="The Meguro River in cherry-blossom season",
            title="Nakameguro at hanami season 10",
            author="Syced",
            license="CC0 1.0",
            license_url="https://creativecommons.org/publicdomain/zero/1.0/",
            source_url="https://commons.wikimedia.org/wiki/File:Nakameguro_at_hanami_season_10.jpg",
        ),
        DemoPhoto(
            file="tokyo-nakameguro-3.jpg",
            caption="Green trees over the Meguro River in summer",
            title="River in Nakameguro 9",
            author="Syced",
            license="CC0 1.0",
            license_url="https://creativecommons.org/publicdomain/zero/1.0/",
            source_url="https://commons.wikimedia.org/wiki/File:River_in_Nakameguro_9.jpg",
        ),
    ],
    "Forest lodge near Naivasha": [
        DemoPhoto(
            file="naivasha-lodge-1.jpg",
            caption="Zebras grazing on a lawn among acacia trees",
            title="Wildlife during dawn walk at Lake Naivasha Sopa resort (13636797183)",
            author="Peter Dowley from Dubai, United Arab Emirates",
            license="CC BY 2.0",
            license_url="https://creativecommons.org/licenses/by/2.0/",
            source_url="https://commons.wikimedia.org/wiki/File:Wildlife_during_dawn_walk_at_Lake_Naivasha_Sopa_resort_(13636797183).jpg",
        ),
    ],
    "Whitewashed house in the Alfama": [
        DemoPhoto(
            file="lisbon-alfama-1.jpg",
            caption="Alfama's terracotta rooftops at dusk, looking towards the river",
            title="Alfama-CCBY",
            author="Miguel Vieira",
            license="CC BY 2.0",
            license_url="https://creativecommons.org/licenses/by/2.0/",
            source_url="https://commons.wikimedia.org/wiki/File:Alfama-CCBY.jpg",
        ),
        DemoPhoto(
            file="lisbon-alfama-2.jpg",
            caption="Tiled houses on a cobbled Alfama street",
            title="Lisboa - Alfama (53866973310)",
            author="Jorge Franganillo",
            license="CC BY 2.0",
            license_url="https://creativecommons.org/licenses/by/2.0/",
            source_url="https://commons.wikimedia.org/wiki/File:Lisboa_-_Alfama_(53866973310).jpg",
        ),
        DemoPhoto(
            file="lisbon-alfama-3.jpg",
            caption="A narrow cobbled alley between pastel walls",
            title="Typical Street in the Ancient Alfama District - Apr 2011",
            author="Ken & Nyetta",
            license="CC BY 2.0",
            license_url="https://creativecommons.org/licenses/by/2.0/",
            source_url="https://commons.wikimedia.org/wiki/File:Typical_Street_in_the_Ancient_Alfama_District_-_Apr_2011.jpg",
        ),
    ],
    "Altbau apartment in Prenzlauer Berg": [
        DemoPhoto(
            file="berlin-prenzlauer-berg-1.jpg",
            caption="Altbau building with a café terrace and climbing plants",
            title="Berlin Prenzlauer Berg Kollwitzstraße 41",
            author="Oh-Berlin.com",
            license="CC BY 2.0",
            license_url="https://creativecommons.org/licenses/by/2.0/",
            source_url="https://commons.wikimedia.org/wiki/File:Berlin_Prenzlauer_Berg_Kollwitzstra%C3%9Fe_41.jpg",
        ),
        DemoPhoto(
            file="berlin-prenzlauer-berg-2.jpg",
            caption="Evening market stalls on Kollwitzplatz",
            title="Christmas market Kollwitzplatz Berlin 2022-12-11 01",
            author="Leonhard Lenz",
            license="CC0 1.0",
            license_url="https://creativecommons.org/publicdomain/zero/1.0/",
            source_url="https://commons.wikimedia.org/wiki/File:Christmas_market_Kollwitzplatz_Berlin_2022-12-11_01.jpg",
        ),
    ],
    "Onsen ryokan suite in Hakone": [
        DemoPhoto(
            file="hakone-ryokan-1.jpg",
            caption="A red torii gate on Lake Ashi in the rain",
            title="August 2009, rain in Hakone -33147",
            author="Syced",
            license="CC0 1.0",
            license_url="https://creativecommons.org/publicdomain/zero/1.0/",
            source_url="https://commons.wikimedia.org/wiki/File:August_2009,_rain_in_Hakone_-33147.jpeg",
        ),
        DemoPhoto(
            file="hakone-ryokan-2.jpg",
            caption="A Japanese maple in autumn colours",
            title="August 2009, Rain in Hakone -93677",
            author="Syced",
            license="CC0 1.0",
            license_url="https://creativecommons.org/publicdomain/zero/1.0/",
            source_url="https://commons.wikimedia.org/wiki/File:August_2009,_Rain_in_Hakone_-93677.jpeg",
        ),
        DemoPhoto(
            file="hakone-ryokan-3.jpg",
            caption="Lake Ashi in mist, seen from the hills",
            title="August 2009, rain in Hakone -48096",
            author="Syced",
            license="CC0 1.0",
            license_url="https://creativecommons.org/publicdomain/zero/1.0/",
            source_url="https://commons.wikimedia.org/wiki/File:August_2009,_rain_in_Hakone_-48096.jpeg",
        ),
    ],
}

DEMO_PHOTO_CREDITS = {
    photo.static_path: {
        "author": photo.author,
        "license": photo.license,
        "license_url": photo.license_url,
        "source_url": photo.source_url,
    }
    for photos in DEMO_PHOTOS.values()
    for photo in photos
}
