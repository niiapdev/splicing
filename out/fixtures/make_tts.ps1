Add-Type -AssemblyName System.Speech
$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(48000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
$texts = @{
  'tts_a' = 'Привет, как дела? Я сказал: иди сюда. Да, да, все хорошо. Сегодня прекрасная погода, и мы идём гулять в парк. Здравствуйте, дорогие друзья! Мы рады приветствовать вас на нашем празднике. Спасибо большое за внимание и хорошего настроения.'
  'tts_b' = 'Привет, привет! Как твои дела, как дела у тебя? Я сказал иди сюда, иди сюда, да, да, всё хорошо. Перевод субтитров и создание озвучки требует времени. Проходишь мимо, проходит время, проходил и будет проходить. Счастье, здоровье, солнце, сердце, лестница, праздник, чувство.'
  'tts_c' = 'Добрый день, уважаемые друзья! Сегодня мы собрались здесь, чтобы сказать самые тёплые слова. Пусть каждый день приносит радость, удачу и вдохновение. Смотри, слушай и улыбайся! Всё будет замечательно, всё будет хорошо.'
  'tts_d' = 'Раз, два, три, четыре, пять — начинаем мы играть. Я люблю смотреть кино, читать книги и слушать музыку. Приходите к нам почаще, друзья! До свидания, до новых встреч!'
}
foreach ($k in $texts.Keys) {
  $s = New-Object System.Speech.Synthesis.SpeechSynthesizer
  $s.SelectVoice('Microsoft Irina Desktop')
  $s.Rate = -1
  $path = Join-Path 'D:\splicing\out\fixtures' ($k + '.wav')
  $s.SetOutputToWaveFile($path, $fmt)
  $s.Speak($texts[$k])
  $s.Dispose()
  Write-Output "$k done"
}
