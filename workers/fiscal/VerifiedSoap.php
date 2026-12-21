<?php
declare(strict_types=1);

/** Transporte de consulta: TLS validado e material A1 somente em memória. */
final class VerifiedSoap extends \NFePHP\Common\Soap\SoapBase
{
    public bool $prepareOnly = false;
    public bool $attempted = false;
    public function send($url, $operation = '', $action = '', $soapver = SOAP_1_2,
                         $parameters = [], $namespaces = [], $request = '', $soapheader = null)
    {
        if ($url !== 'https://www1.nfe.fazenda.gov.br/NFeDistribuicaoDFe/NFeDistribuicaoDFe.asmx') {
            throw new RuntimeException('FISCAL_ENDPOINT_BLOCKED');
        }
        $body = $this->makeEnvelopeSoap($request, $namespaces, $soapver, $soapheader);
        if ($this->prepareOnly) throw new RuntimeException('FISCAL_REQUEST_PREPARED');
        $curl = curl_init($url);
        $response = '';
        curl_setopt_array($curl, [
            CURLOPT_POST => true, CURLOPT_POSTFIELDS => $body,
            CURLOPT_HTTPHEADER => ['Content-Type: application/soap+xml; charset=utf-8; action="' . $action . '"'],
            CURLOPT_SSL_VERIFYPEER => true, CURLOPT_SSL_VERIFYHOST => 2,
            CURLOPT_SSLVERSION => CURL_SSLVERSION_TLSv1_2,
            CURLOPT_CAINFO => __DIR__ . '/cacert.pem',
            CURLOPT_SSLCERT_BLOB => (string)$this->certificate->publicKey . (string)$this->certificate->chainKeys,
            CURLOPT_SSLKEY_BLOB => (string)$this->certificate->privateKey,
            CURLOPT_FOLLOWLOCATION => false, CURLOPT_PROTOCOLS => CURLPROTO_HTTPS,
            CURLOPT_CONNECTTIMEOUT => 15, CURLOPT_TIMEOUT => 45,
            CURLOPT_PROXY => '',
            CURLOPT_WRITEFUNCTION => static function ($handle, string $chunk) use (&$response): int {
                if (strlen($response) + strlen($chunk) > 8 * 1024 * 1024) return 0;
                $response .= $chunk;
                return strlen($chunk);
            }
        ]);
        $this->attempted = true;
        if (curl_exec($curl) === false || curl_getinfo($curl, CURLINFO_HTTP_CODE) !== 200) {
            throw new RuntimeException('FISCAL_TRANSPORT_FAILED');
        }
        return $response;
    }
}
