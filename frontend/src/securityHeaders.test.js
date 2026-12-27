import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

const vercelConfig = JSON.parse(
  readFileSync(new URL('../../vercel.json', import.meta.url), 'utf8'),
);
const globalHeaders = vercelConfig.headers.find(({ source }) => source === '/(.*)');
const csp = globalHeaders?.headers.find(({ key }) => key === 'Content-Security-Policy')?.value;

function cspDirective(name) {
  return csp
    ?.split(';')
    .map((directive) => directive.trim())
    .find((directive) => directive.startsWith(`${name} `));
}

test('production CSP permits only the Google Identity stylesheet origin', () => {
  assert.equal(
    cspDirective('style-src'),
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://accounts.google.com",
  );
});

test('production CSP permits the Google Maps embed used on property pages', () => {
  assert.equal(
    cspDirective('frame-src'),
    'frame-src https://accounts.google.com https://www.google.com https://vercel.live https://*.vercel.live',
  );
});

test('production CSP limits remote property images to the Caixa catalog origin', () => {
  assert.equal(
    cspDirective('img-src'),
    "img-src 'self' data: blob: https://venda-imoveis.caixa.gov.br https://vercel.live https://*.vercel.live",
  );
});

// Sem conta, /imovel/{id} mostra a tela de entrada. A versão para a busca é a
// página pública do imóvel em www.argosleiloes.com.br/imoveis/caixa/.
test('only property routes of the app are kept out of search results', () => {
  const noindexSources = vercelConfig.headers
    .filter(({ headers }) => headers.some(({ key, value }) => key === 'X-Robots-Tag' && value === 'noindex'))
    .map(({ source }) => source);
  assert.deepEqual(noindexSources, ['/imovel/(.*)']);
});
