<?php
/** Worker 1: apenas inspeção de A1 e distribuição de DF-e. Nunca emite eventos. */
declare(strict_types=1);
ini_set('display_errors', '0');
ini_set('log_errors', '0');
require __DIR__ . '/vendor/autoload.php';
require __DIR__ . '/VerifiedSoap.php';

use NFePHP\Common\Certificate;
use NFePHP\NFe\Tools;

function reject(string $code): never { throw new RuntimeException($code); }
try {
    $raw = stream_get_contents(STDIN, 4 * 1024 * 1024 + 1);
    if (strlen($raw) > 4 * 1024 * 1024) reject('FISCAL_REQUEST_TOO_LARGE');
    $r = json_decode($raw, true, 32, JSON_THROW_ON_ERROR);
    if (($r['protocol'] ?? null) !== 1 || !in_array($r['operation'] ?? '', ['health', 'inspect', 'prepare', 'distribute'], true)) reject('FISCAL_REQUEST_INVALID');
    if ($r['operation'] === 'health') {
        $data = ['worker_version' => '1.0.0', 'php_version' => PHP_VERSION, 'nfephp_version' => \Composer\InstalledVersions::getPrettyVersion('nfephp-org/sped-nfe')];
    } else {
        if (!is_string($r['pfx'] ?? null) || !is_string($r['password'] ?? null) || !preg_match('/^\d{14}$/D', $r['tax_id'] ?? '')) reject('CERTIFICATE_REQUEST_INVALID');
        $pfx = base64_decode($r['pfx'], true);
        if ($pfx === false || strlen($pfx) > 1024 * 1024) reject('CERTIFICATE_TOO_LARGE');
        try { $certificate = Certificate::readPfx($pfx, $r['password']); }
        catch (Throwable) { reject('CERTIFICATE_OPEN_FAILED'); }
        if ($certificate->getCnpj() !== $r['tax_id']) reject('CERTIFICATE_COMPANY_MISMATCH');
        $now = new DateTimeImmutable('now');
        if ($certificate->getValidFrom() > $now || $certificate->getValidTo() <= $now) reject('CERTIFICATE_OUTSIDE_VALIDITY');
        $data = ['tax_id' => $certificate->getCnpj(), 'valid_from' => $certificate->getValidFrom()->format(DATE_ATOM),
            'valid_until' => $certificate->getValidTo()->format(DATE_ATOM), 'fingerprint' => openssl_x509_fingerprint((string)$certificate->publicKey, 'sha256')];
        if (in_array($r['operation'], ['prepare','distribute'], true)) {
            if (!preg_match('/^\d{15}$/D', $r['nsu'] ?? '') || !in_array($r['uf'] ?? '', ['AC','AL','AP','AM','BA','CE','DF','ES','GO','MA','MT','MS','MG','PA','PB','PR','PE','PI','RJ','RN','RS','RO','RR','SC','SP','SE','TO'], true)) reject('FISCAL_QUERY_INVALID');
            $config = json_encode(['atualizacao' => date('Y-m-d H:i:s'), 'tpAmb' => 1, 'razaosocial' => 'Consulta autorizada Pari',
                'siglaUF' => $r['uf'], 'cnpj' => $r['tax_id'], 'schemes' => 'PL_010_V1.30', 'versao' => '4.00'], JSON_THROW_ON_ERROR);
            $tools = new Tools($config, $certificate);
            $tools->model(55);
            $soap = new VerifiedSoap();
            $soap->prepareOnly = $r['operation'] === 'prepare';
            $soap->timeout(35);
            $tools->loadSoapClass($soap);
            try { $response = $tools->sefazDistDFe((int)$r['nsu']); }
            catch (RuntimeException $prepared) {
                if ($r['operation'] === 'prepare' && $prepared->getMessage() === 'FISCAL_REQUEST_PREPARED') {
                    echo json_encode(['protocol'=>1,'ok'=>true,'data'=>['request_prepared'=>true,'network_called'=>false,'tls_verification'=>true]]);
                    exit(0);
                }
                throw $prepared;
            }
            if (strlen($response) > 8 * 1024 * 1024 || stripos($response, '<!DOCTYPE') !== false || stripos($response, '<!ENTITY') !== false) reject('FISCAL_RESPONSE_INVALID');
            $xml = new DOMDocument();
            if (!$xml->loadXML($response, LIBXML_NONET)) reject('FISCAL_RESPONSE_INVALID');
            $xpath = new DOMXPath($xml);
            $status = $xpath->evaluate('string(//*[local-name()="retDistDFeInt"]/*[local-name()="cStat"])');
            $last = $xpath->evaluate('string(//*[local-name()="retDistDFeInt"]/*[local-name()="ultNSU"])');
            $max = $xpath->evaluate('string(//*[local-name()="retDistDFeInt"]/*[local-name()="maxNSU"])');
            if (!preg_match('/^\d{3}$/D', $status) || (in_array($status, ['137','138'], true) && (!preg_match('/^\d{15}$/D', $last) || !preg_match('/^\d{15}$/D', $max)))) reject('FISCAL_RESPONSE_INVALID');
            $documents = [];
            foreach ($xpath->query('//*[local-name()="retDistDFeInt"]/*[local-name()="loteDistDFeInt"]/*[local-name()="docZip"]') as $document) {
                if (count($documents) >= 50) reject('FISCAL_RESPONSE_TOO_LARGE');
                $compressed = base64_decode($document->textContent, true);
                $content = $compressed === false ? false : gzdecode($compressed, 2 * 1024 * 1024);
                if ($content === false || strlen($content) > 2 * 1024 * 1024 || !mb_check_encoding($content, 'UTF-8')) reject('FISCAL_DOCUMENT_INVALID');
                $documents[] = ['nsu' => $document->getAttribute('NSU'), 'schema' => $document->getAttribute('schema'), 'xml' => $content];
            }
            $data = ['status' => $status, 'last_nsu' => $last, 'max_nsu' => $max, 'documents' => $documents];
        }
    }
    echo json_encode(['protocol' => 1, 'ok' => true, 'data' => $data], JSON_THROW_ON_ERROR | JSON_INVALID_UTF8_SUBSTITUTE);
} catch (Throwable $error) {
    $message = $error->getMessage();
    $safe = preg_match('/^(FISCAL|CERTIFICATE)_[A-Z_]{2,64}$/D', $message) ? $message : (isset($soap) && !$soap->attempted ? 'FISCAL_PREPARATION_FAILED' : 'FISCAL_WORKER_FAILED');
    echo json_encode(['protocol' => 1, 'ok' => false, 'error' => $safe]);
}
