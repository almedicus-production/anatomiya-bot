import json
import re

def clean_span(match):
    inner = match.group(1)
    # Replace any newlines and multiple spaces with a single clean space
    cleaned = re.sub(r'\s+', ' ', inner).strip()
    return f'<span class="latin-term">{cleaned}</span>'

def clean_answer_text(ans):
    # 1. Clean spaces/newlines inside latin-term spans
    ans = re.sub(r'<span class=["\']latin-term["\']>(.*?)</span>', clean_span, ans, flags=re.DOTALL)
    
    # 2. Clean parentheses wrapping around latin terms like "( <span..." -> "(<span..."
    ans = re.sub(r'\(\s+<span class="latin-term">', '(<span class="latin-term">', ans)
    ans = re.sub(r'</span>\s+\)', '</span>)', ans)
    
    # 3. Clean spurious question list in Ticket 1 Q1 if present
    spurious = (
        "Peshona suyagi tuzilishini ayting.\n"
        "2.Muskullar yordamchi apparatini aytib bering.\n"
        "3.Tashqi burun anatomiyasi.\n"
        "4.Erkaklik a’zosi(olat) anatomiyasi.\n"
        "5.Orqa miya va uning pardalari.\n"
    )
    if spurious in ans:
        ans = ans.replace(spurious, "")
        
    return ans

# Load data_anatomy.js
with open('d:/works/Almedicus/anatomy-exam/js/data_anatomy.js', 'r', encoding='utf-8') as f:
    text = f.read()

prefix = text[:text.find('{')]
json_str = text[text.find('{'):text.rfind('}')+1]
data = json.loads(json_str)

changed = 0
for t in data['tickets']:
    for q in t['questions']:
        old_ans = q.get('answer', '')
        new_ans = clean_answer_text(old_ans)
        if new_ans != old_ans:
            q['answer'] = new_ans
            changed += 1

print(f'Cleaned answers in {changed} questions!')

# Write back data_anatomy.js
with open('d:/works/Almedicus/anatomy-exam/js/data_anatomy.js', 'w', encoding='utf-8') as f:
    f.write('// Anatomiya Yordamchi — A.G\'. Ahmedov Darsligi Asosidagi 50 Bilet (250 Savol) Ma\'lumotlar Bazasi (Digital Legends & HD PDF)\nwindow.ANATOMY_DATA = ' + json.dumps(data, ensure_ascii=False, indent=2) + ';\n')

# Write back bot_data.json
with open('d:/works/Almedicus/anatomy-bot/bot_data.json', 'w', encoding='utf-8') as f:
    json.dump(data, f, ensure_ascii=False, indent=2)

print('Updated data_anatomy.js and bot_data.json successfully!')
