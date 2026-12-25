/** The choice "newest or oldest first", shared by the pages with photos. */
import { element } from "./dom";

const ORDER_KEY = "photo-order";

export function setupPhotoOrder(onChange: () => void): () => boolean {
    const order = element<HTMLSelectElement>("photo-order");
    order.value = localStorage.getItem(ORDER_KEY) === "old" ? "old" : "new";
    order.addEventListener("change", () => {
        localStorage.setItem(ORDER_KEY, order.value);
        onChange();
    });
    return () => order.value === "old";
}
