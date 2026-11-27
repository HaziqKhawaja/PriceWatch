import { useNavigate } from "react-router";
import { useMarkRead, type Notification } from "@/api/queries/notifications";

/** Returns a handler that marks a notification read and opens its product. */
export function useOpenNotification(after?: () => void) {
  const navigate = useNavigate();
  const { mutate } = useMarkRead();
  return (n: Notification) => {
    mutate(n.id);
    after?.();
    navigate(`/products/${n.product_id}`);
  };
}
