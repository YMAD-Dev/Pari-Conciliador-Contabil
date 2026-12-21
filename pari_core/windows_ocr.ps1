$ErrorActionPreference='Stop'
[Console]::InputEncoding=New-Object System.Text.UTF8Encoding($false)
[Console]::OutputEncoding=New-Object System.Text.UTF8Encoding($false)
try {
    Add-Type -AssemblyName System.Runtime.WindowsRuntime
    $null=[Windows.Storage.Streams.InMemoryRandomAccessStream,Windows.Storage.Streams,ContentType=WindowsRuntime]
    $null=[Windows.Storage.Streams.DataWriter,Windows.Storage.Streams,ContentType=WindowsRuntime]
    $null=[Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
    $null=[Windows.Graphics.Imaging.SoftwareBitmap,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
    $null=[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
    $null=[Windows.Media.Ocr.OcrResult,Windows.Foundation,ContentType=WindowsRuntime]
    $null=[Windows.Data.Pdf.PdfDocument,Windows.Data.Pdf,ContentType=WindowsRuntime]
    $script:asTask=([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.IsGenericMethodDefinition -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1)
    function AwaitResult($operation,$resultType) {
        $task=$script:asTask.MakeGenericMethod($resultType).Invoke($null,@($operation))
        $task.GetAwaiter().GetResult()
    }
    function AwaitAction($operation) {
        $method=([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and -not $_.IsGenericMethodDefinition -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncAction' } | Select-Object -First 1)
        $task=$method.Invoke($null,@($operation));$task.GetAwaiter().GetResult()
    }
    $raw=[Console]::In.ReadToEnd()
    if ($raw.Length -gt 23000000) {throw 'BOUND'}
    $request=$raw | ConvertFrom-Json
    $bytes=[Convert]::FromBase64String($request.content)
    if ($bytes.Length -gt 16777216 -or $request.page -lt 1 -or $request.page -gt 100) {throw 'BOUND'}
    $engine=[Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
    if ($null -eq $engine) {throw 'OCR_RUNTIME_REQUIRED'}
    $stream=New-Object Windows.Storage.Streams.InMemoryRandomAccessStream
    $writer=New-Object Windows.Storage.Streams.DataWriter($stream)
    $writer.WriteBytes($bytes)
    $null=AwaitResult ($writer.StoreAsync()) ([UInt32])
    $null=$writer.DetachStream();$writer.Dispose();$stream.Seek(0)
    $imageStream=$stream
    if ($request.format -eq 'pdf') {
        $pdf=AwaitResult ([Windows.Data.Pdf.PdfDocument]::LoadFromStreamAsync($stream)) ([Windows.Data.Pdf.PdfDocument])
        if ($request.page -gt $pdf.PageCount) {throw 'PAGE'}
        $pdfPage=$pdf.GetPage([UInt32]($request.page-1))
        $imageStream=New-Object Windows.Storage.Streams.InMemoryRandomAccessStream
        $null=AwaitAction ($pdfPage.RenderToStreamAsync($imageStream));$imageStream.Seek(0)
    }
    $decoder=AwaitResult ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($imageStream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bitmap=AwaitResult ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    if ($bitmap.PixelWidth -gt [Windows.Media.Ocr.OcrEngine]::MaxImageDimension -or $bitmap.PixelHeight -gt [Windows.Media.Ocr.OcrEngine]::MaxImageDimension) {throw 'DIMENSIONS'}
    $result=AwaitResult ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
    if ($result.Text.Length -gt 200000) {throw 'TEXT_BOUND'}
    @{text=$result.Text;confidence=$null;provider='windows-media-ocr';language=$engine.RecognizerLanguage.LanguageTag} | ConvertTo-Json -Compress
    $bitmap.Dispose();$imageStream.Dispose();$stream.Dispose()
} catch {
    [Console]::Out.WriteLine('{"error":"OCR_RUNTIME_REQUIRED_OR_DOCUMENT_UNSUPPORTED"}')
    exit 1
}
