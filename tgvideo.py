import os
import asyncio
import whisper
import ssl
import numpy as np
import traceback
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from moviepy.editor import VideoFileClip, CompositeVideoClip, ImageClip, ColorClip

# Настройка для загрузки моделей на macOS
ssl._create_default_https_context = ssl._create_unverified_context

# --- КОНФИГУРАЦИЯ ---
API_TOKEN = '8725175344:AAESsdwYdz-s7Wr5_7WeTrWbmyGqKQ7DgLY'
bot = Bot(token=API_TOKEN)
dp = Dispatcher()

print("--- [0/5] Загрузка нейросети Whisper... ---")
model = whisper.load_model("tiny", device="cpu")

TEMP_DIR = "bot_temp"
if not os.path.exists(TEMP_DIR):
    os.makedirs(TEMP_DIR)

def create_pillow_subs(text, duration, video_width, video_height):
    """Создает субтитры"""
    font_size = 40 
    img_w = int(video_width * 0.9)
    img = Image.new('RGBA', (img_w, 250), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    try:
        # Для Mac
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", font_size)
    except:
        font = ImageFont.load_default()

    text = text.upper().strip() or "..."
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    x, y = (img_w - tw) / 2, (250 - th) / 2

    for dx, dy in [(-3,-3), (-3,3), (3,-3), (3,3), (0,3), (0,-3), (3,0), (-3,0)]:
        draw.text((x+dx, y+dy), text, font=font, fill="black")
    draw.text((x, y), text, font=font, fill="white")

    return (ImageClip(np.array(img))
            .set_duration(max(0.1, duration))
            .set_position(('center', video_height * 0.7)))

def process_video_to_shorts(input_path, output_path):
    """Создает Shorts 9:16. Исправлена ошибка IndexError."""
    print(f"\n>>> ОБРАБОТКА SHORTS: {input_path}")
    
    # Загружаем клип без аудио для начала, чтобы избежать конфликтов
    clip = VideoFileClip(input_path)
    duration = clip.duration
    
    # 1. Извлекаем звук отдельно для Whisper
    temp_audio = os.path.join(TEMP_DIR, "temp_audio.mp3")
    clip.audio.write_audiofile(temp_audio, codec='libmp3lame', verbose=False, logger=None)

    # 2. Распознавание текста
    print("--- [3/5] Whisper: Распознавание... ---")
    result = model.transcribe(temp_audio, language="ru")

    # 3. Настройка размеров 9:16
    target_w, target_h = 720, 1280
    
    # Создаем черный фон нужного размера (база)
    background_base = ColorClip(size=(target_w, target_h), color=(0,0,0)).set_duration(duration)

    # Размытый задний план (берем первый кадр или короткий кусок, чтобы не было IndexError)
    # Это самый стабильный способ сделать фон без ошибок обработки кадров
    bg_frame = clip.get_frame(0)
    bg_image = Image.fromarray(bg_frame).resize((target_w, target_h), Image.Resampling.LANCZOS)
    bg_image = bg_image.filter(ImageFilter.GaussianBlur(radius=20))
    bg_clip = ImageClip(np.array(bg_image)).set_duration(duration)
    
    # Основное видео (лицевое)
    # Масштабируем по ширине 720, сохраняя пропорции
    main_clip = clip.resize(width=target_w)
    main_clip = main_clip.set_position('center')

    # 4. Субтитры
    subs = []
    for s in result.get('segments', []):
        txt_clip = create_pillow_subs(s['text'], s['end'] - s['start'], target_w, target_h)
        subs.append(txt_clip.set_start(s['start']))

    # 5. Сборка
    print("--- [5/5] Финальный рендеринг... ---")
    # Собираем: Базовый черный -> Размытый фон -> Видео -> Субтитры
    final = CompositeVideoClip([background_base, bg_clip, main_clip] + subs, size=(target_w, target_h))
    final.audio = clip.audio # Возвращаем оригинальный звук

    # Запись. preset="ultrafast" помогает избежать многих ошибок на M1/M2
    final.write_videofile(output_path, codec="libx264", audio_codec="aac", fps=24, preset="ultrafast", logger=None)

    clip.close()
    final.close()
    if os.path.exists(temp_audio): os.remove(temp_audio)

@dp.message(Command("start"))
async def start(message: types.Message):
    await message.answer("Пришли видео — сделаю стабильный Shorts 9:16 с субтитрами!")

@dp.message(F.video)
async def handle_video(message: types.Message):
    msg = await message.answer("📥 Загрузка...")
    in_p = os.path.join(TEMP_DIR, "in_v.mp4")
    out_p = os.path.join(TEMP_DIR, "out_s.mp4")
    
    file = await bot.get_file(message.video.file_id)
    await bot.download_file(file.file_path, in_p)

    await msg.edit_text("⏳ Обработка Shorts (9:16)... Исправляю ошибки индексов.")

    try:
        await asyncio.to_thread(process_video_to_shorts, in_p, out_p)
        await message.answer_video(video=types.FSInputFile(out_p), caption="Готово! Теперь без ошибок. ✨")
        await msg.delete()
    except Exception as e:
        traceback.print_exc()
        await message.answer(f"❌ Ошибка рендеринга: {e}")
    finally:
        for p in [in_p, out_p]:
            if os.path.exists(p): os.remove(p)

async def main():
    print("\n--- СТАБИЛЬНЫЙ БОТ ЗАПУЩЕН ---")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())