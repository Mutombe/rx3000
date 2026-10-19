/** Asking for one product, and getting a product back.
 *
 *  `GET /api/products/{id}` does not return a product. It returns everything
 *  the product RECORD PAGE needs - the product, its batches, its movements,
 *  its shelf figures and its price history - with the product itself one
 *  level down:
 *
 *      { product: {...}, batches: [...], movements: [...], shelf: {...} }
 *
 *  Three screens called it as though it returned a product. Two of them had
 *  quietly grown `(p as any).product ?? p` at the call site, which is somebody
 *  meeting this and fixing it where they stood. The third was the till, and
 *  there it put a basket line on the screen whose product was the wrapper: no
 *  id, no name, and no price. The line showed nothing to charge, and a
 *  product added minutes earlier looked as though its price had not saved.
 *
 *  So the unwrapping happens once, here, and the footgun is not left lying
 *  about for the fourth caller. `?? res` because the endpoint may one day be
 *  flattened and this should keep working if it is.
 */
import { api } from "./api";
import type { Product } from "./types";

export async function fetchProduct(id: number): Promise<Product> {
  const res = await api.get<Product | { product: Product }>(`/api/products/${id}`);
  return ((res as { product?: Product }).product ?? res) as Product;
}
