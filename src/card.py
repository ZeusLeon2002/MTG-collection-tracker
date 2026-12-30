from typing import Any, Optional, Tuple
'\nStores the data for a MTG Card\n'

class Card:

    def __init__(self, j: dict[str, Any]):
        self.name = j['name'].strip()
        self.flavor_name = (j.get('flavor_name') or '').strip()
        faces = j.get('card_faces') or []
        if not self.flavor_name and len(faces) > 1 and any((face.get('flavor_name') for face in faces)):
            self.flavor_name = ' // '.join(((face.get('flavor_name') or face.get('printed_name') or face.get('name') or '').strip() for face in faces))
        printed_name = (j.get('printed_name') or '').strip()
        if not printed_name and len(faces) > 1 and any((face.get('printed_name') for face in faces)):
            printed_name = ' // '.join(((face.get('printed_name') or face.get('name') or '').strip() for face in faces))
        self.display_name = self.flavor_name or printed_name
        self.set_code = (j.get('set') or '').strip().upper()
        self.collector_number = (j.get('collector_number') or '').strip()
        if not self.display_name and self.set_code == 'OM1' and (self.collector_number == '21'):
            self.display_name = 'Surris, Spidersilk Innovator // Surris, Silk-Tech Vanguard'
        if not self.display_name:
            self.display_name = self.name
        self.rarity = j['rarity'].strip()
        self.id = j['id'].strip()
        self.oracle_id = (j.get('oracle_id') or '').strip()
        self.uri = j['scryfall_uri'].strip()
        self.lang = j['lang'].strip()
        type_line = j.get('type_line') or ' // '.join((face['type_line'] for face in j.get('card_faces', []) if face.get('type_line')))
        self.super_type, self.type, self.sub_type = self.split_types(type_line)
        self.foil = j['foil']
        self.nonfoil = j['nonfoil']
        self.set_name = j['set_name'].strip()
        self.collector_number = j['collector_number']
        self.artist = (j.get('artist') or '').strip()
        try:
            self.image_uris = j['image_uris']
        except KeyError:
            self.image_uris = {'small': None, 'normal': None, 'large': None, 'png': None, 'art_crop': None, 'border_crop': None}
        try:
            self.illustration_id = j['illustration_id']
        except KeyError:
            self.illustration_id = None
        self.booster = j['booster']
        prices = j.get('prices') or {}
        self.price_usd = prices.get('usd')
        self.price_foil_usd = prices.get('usd_foil')
        self.price_etched_usd = prices.get('usd_etched')
        colors = j.get('color_identity')
        if not colors:
            colors = sorted({color for face in j.get('card_faces', []) for color in face.get('color_identity', [])})
        self.color_identity = ''.join(colors)

    def to_csv_row(self) -> list[Any]:
        values = (self.name, self.display_name, self.flavor_name, self.rarity, self.id, self.oracle_id, self.uri, self.lang, self.super_type, self.type, self.sub_type, self.foil, self.nonfoil, self.set_name, self.collector_number, self.artist, self.illustration_id, self.booster, self.price_usd, self.price_foil_usd, self.price_etched_usd, self.color_identity)
        return [self._spreadsheet_safe(value) for value in values]

    @staticmethod
    def _spreadsheet_safe(value: Any) -> Any:
        if isinstance(value, str) and value.lstrip(' \t\r\n').startswith(('=', '+', '-', '@')):
            return "'" + value
        return value

    def get_csv_header(self) -> str:
        """
        Returns a the header format for a card csv files
        
        :return string: csv formated string for a card's header row
        """
        return 'name,display_name,flavor_name,rarity,id,oracle_id,uri,lang,super_type,type,sub_type,foil,nonfoil,set_name,collector_number,artist,illustration_id,booster,price_usd,price_foil_usd,price_etched_usd,color_identity\n'

    @staticmethod
    def split_types(type_line: str) -> Tuple[Optional[str], str, Optional[str]]:
        """
        Splits the creature type into super-type, type, and sub-type
        
        :param type_line: the line type of the creature
        
        :return: (str, str, str): (super-type, type, sub-type)
        """
        if '//' in type_line:
            split_faces = type_line.split('//')
            backside = split_faces[1].strip()
            back_item = backside.split('—')[-1].strip()
            type_line = split_faces[0] + '// ' + back_item
        split_hyphen = type_line.split('—')
        split_hyphen = [x.strip() for x in split_hyphen]
        if len(split_hyphen) == 1:
            return (None, split_hyphen[0].strip(), None)
        else:
            split_spaces = split_hyphen[0].split(' ')
            if len(split_spaces) == 1:
                return (None, split_spaces[0].strip(), split_hyphen[1].strip())
            else:
                return (split_spaces[0].strip(), split_spaces[1].strip(), split_hyphen[1].strip())
