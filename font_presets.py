"""Small, validated snapshots of entry typography and color preferences."""
import copy
import json
import os
import re
import tempfile
import uuid
from entry_fonts import normalize_font

PARTS=('headword','reading','definition','example','frequency','pitch')
DEFAULTS=dict(zip(PARTS,(28,14,15,15,12,14)))


def entry_colors(settings):
    """Only the six entry colors and their switches belong to a color preset."""
    result = {}
    for part in PARTS:
        color = settings.get('entry_color_' + part)
        if not isinstance(color, str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', color):
            color = '#ffffff'
        result['entry_color_' + part] = color
        result['entry_override_' + part] = bool(settings.get('entry_override_' + part))
    return result


def color_preset(directory, settings, action, identifier='', before=''):
    # Read on demand instead of shipping every swatch with every preference change.
    path = directory / 'entry-colors.json'
    try:
        items = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        items = []
    if not isinstance(items, list):
        raise ValueError('Invalid color preset list.')
    by_id = {}
    for item in items:
        if (not isinstance(item, dict) or not isinstance(item.get('values'), dict)
                or not isinstance(item.get('id'), str) or not re.fullmatch('[a-f0-9]{32}', item['id'])
                or item['id'] in by_id):
            raise ValueError('Invalid color preset.')
        item['values'] = entry_colors(item['values'])
        by_id[item['id']] = item
    if action == 'list':
        return {'items': items}
    if action == 'save':
        identifier = uuid.uuid4().hex
        items.append({'id': identifier, 'values': entry_colors(settings)})
    elif identifier not in by_id:
        raise ValueError('Color preset no longer exists.')
    elif action == 'load':
        return {'values': by_id[identifier]['values']}
    elif action == 'delete':
        items.remove(by_id[identifier])
    elif action == 'move':
        if before and before not in by_id:
            raise ValueError('Color preset no longer exists.')
        if before == identifier:
            return {'items': items}
        item = by_id[identifier]
        items.remove(item)
        items.insert(items.index(by_id[before]) if before else len(items), item)
    else:
        raise ValueError('Unknown color preset action.')
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('w', dir=directory, delete=False, encoding='utf-8') as stream:
        json.dump(items, stream)
    os.replace(stream.name, path)
    return {'items': items, 'id': identifier}


def snapshot(settings,groups=('color',)):
    result={'font_family':normalize_font(settings.get('font_family',''))}
    for part in PARTS:
        try:size=int(settings.get('font_'+part,DEFAULTS[part]))
        except (ValueError,TypeError):size=DEFAULTS[part]
        result['font_'+part]=max(8,min(72,size))
        color=settings.get('entry_color_'+part,'#ffffff')
        result['entry_color_'+part]=color if isinstance(color,str) and re.fullmatch(r'#[0-9a-fA-F]{6}',color) else '#ffffff'
        result['entry_override_'+part]=bool(settings.get('entry_override_'+part,False))
    for key in ('entry_order','entry_order_horizontal','entry_order_vertical'):
        order=settings.get(key,[])
        if isinstance(order,list) and len(order)==6 and all(isinstance(part,str) for part in order) and set(order)==set(PARTS):result[key]=list(order)
    result['vertical_entries']=bool(settings.get('vertical_entries',False))
    if 'entry_column_characters' in settings:
        try:result['entry_column_characters']=max(4,min(80,int(settings['entry_column_characters'])))
        except (ValueError,TypeError):pass
    for key in ('entry_position_horizontal','entry_position_vertical'):
        if isinstance(settings.get(key),(int,float)):result[key]=max(0,min(100,settings[key]))
    if 'color' not in groups:result={}
    elif 'text_color_mode' in settings:
        mode=settings.get('text_color_mode');result['text_color_mode']=mode if mode in ('automatic','black','white','custom') else 'automatic'
        color=settings.get('custom_text_color','#ffffff');result['custom_text_color']=color if isinstance(color,str) and re.fullmatch(r'#[0-9a-fA-F]{6}',color) else '#ffffff'
    keys=[]
    if 'avatar' in groups:
        keys+=['avatar_offset_x','avatar_offset_y','avatar','avatar_folder','avatar_seconds','avatar_order','avatar_crossfade','avatar_fade_ms','avatar_enabled','avatar_hidden','avatar_fill_pane','avatar_mirror_x','avatar_mirror_y','avatar_auto_mirror_sides','avatar_auto_mirror_vertical','avatar_image_blur','avatar_image_opacity','avatar_corner_radius','avatar_corner_mode','avatar_background_color','avatar_background_opacity','avatar_blur']
    if 'background' in groups:
        keys+=['background_image','background_folder','background_seconds','background_order','background_crossfade','background_fade_ms','background_hidden','background_mirror_x','background_mirror_y','background_auto_mirror_sides','background_auto_mirror_vertical','dictionary_image_blur','dictionary_image_opacity','dictionary_corner_radius','dictionary_corner_mode','panel_color','panel_darkness','blur_px']
        keys+=['background_show_'+pane for pane in ('dictionary','popup','stats','translation','settings')]
    for key in keys:
        value=settings.get(key)
        if isinstance(value,str) and len(value)<=8192:result[key]=value
        elif isinstance(value,bool):result[key]=value
        elif isinstance(value,(int,float)) and ( -100<=value<=100 if key in ('avatar_offset_x','avatar_offset_y') else 0<=value<=86400):result[key]=value
    return result


def load_presets(raw):
    result=[];seen=set()
    for item in raw if isinstance(raw,list) else []:
        if len(result)==10:break
        if not isinstance(item,dict) or not isinstance(item.get('values'),dict):continue
        identifier=item.get('id')
        if not isinstance(identifier,str) or not identifier or identifier in seen:continue
        seen.add(identifier)
        label=item.get('label')
        groups=[group for group in item.get('groups',['color']) if group in ('color','avatar','background')] if isinstance(item.get('groups',['color']),list) else ['color']
        result.append({'groups':groups,'id':identifier,'label':label if isinstance(label,str) and label else 'Preset '+str(len(result)+1),'values':snapshot(item['values'],groups)})
    return result


def edit_presets(raw,settings,action,identifier='',groups=('color',)):
    presets=load_presets(raw)
    if action=='save':
        groups=[group for group in groups if group in ('color','avatar','background')]
        if not groups:raise ValueError('Select at least one item to save.')
        if len(presets)>=10:raise ValueError('Ten presets are already saved.')
        labels={item['label'] for item in presets}
        label=next('Preset '+str(i) for i in range(1,11) if 'Preset '+str(i) not in labels)
        presets.append({'id':uuid.uuid4().hex,'label':label,'groups':groups,'values':snapshot(settings,groups)})
        return presets,None
    index=next((i for i,item in enumerate(presets) if item['id']==identifier),None)
    if index is None:raise ValueError('Preset no longer exists.')
    if action=='apply':return presets,copy.deepcopy(presets[index]['values'])
    if action=='overwrite':presets[index]['values']=snapshot(settings,presets[index]['groups'])
    elif action=='delete':presets.pop(index)
    else:raise ValueError('Unknown preset action.')
    return presets,None
