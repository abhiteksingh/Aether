import asyncio
import os
import winrt.windows.graphics.imaging as imaging
import winrt.windows.media.ocr as ocr
import winrt.windows.storage as storage

class NoTextRecognition(Exception):
    pass

async def ocr_image_file_async(file_path: str) -> str:
    abs_path = os.path.abspath(file_path)
    storage_file = await storage.StorageFile.get_file_from_path_async(abs_path)
    stream = await storage_file.open_async(storage.FileAccessMode.READ)
    decoder = await imaging.BitmapDecoder.create_async(stream)
    software_bitmap = await decoder.get_software_bitmap_async()

    engine = ocr.OcrEngine.try_create_from_user_profile_languages()
    if not engine:
        raise NoTextRecognition("Windows has no text recognition for this user's languages")

    result = await engine.recognize_async(software_bitmap)
    return "\n".join(line.text for line in result.lines)

def perform_ocr(image_path: str) -> str:
    return asyncio.run(ocr_image_file_async(image_path))
