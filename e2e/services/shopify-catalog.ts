// What the pretend Shopify store sells: the same products from its Admin API
// (fake-externals) and on its storefront (customer-site).

export interface CatalogVariant { id: number; onSale: boolean; size?: string }

export interface CatalogProduct {
  id: number
  title: string
  handle: string
  variants: CatalogVariant[]
  onOnlineStore: boolean
}

const product = (id: number, title: string, variants: CatalogVariant[], onOnlineStore = true): CatalogProduct =>
  ({ id, title, handle: title.toLowerCase().replaceAll(' ', '-'), variants, onOnlineStore })

// One to buy, one that sells out after the search (the site's cart refuses variant 222),
// one with sizes to choose, one not on sale, and one the Online Store doesn't sell.
export const catalog: CatalogProduct[] = [
  product(1, 'E2E Mug', [{ id: 111, onSale: true }]),
  product(2, 'E2E Cap', [{ id: 222, onSale: true }]),
  product(3, 'E2E Shirt', [{ id: 331, onSale: false, size: 'S' }, { id: 332, onSale: true, size: 'M' }]),
  product(4, 'E2E Poster', [{ id: 444, onSale: false }]),
  product(5, 'E2E Draft', [{ id: 555, onSale: true }], false),
]

/** Every product's price, in cents. */
export const PRICE_CENTS = 4000
