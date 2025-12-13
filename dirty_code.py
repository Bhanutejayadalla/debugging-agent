import sun.misc.Unsafe;
import java.lang.reflect.Field;
import java.util.concurrent.atomic.AtomicReference;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

public class HFTMatchingEngine {
    private static final Unsafe unsafe;
    static {
        try {
            Field f = Unsafe.class.getDeclaredField("theUnsafe");
            f.setAccessible(true);
            unsafe = (Unsafe) f.get(null);
        } catch (Exception e) {
            throw new RuntimeException(e);
        }
    }

    static class Order {
        long id;
        long price;
        long qty;
        boolean isBuy;
        boolean active;
        long memoryAddress;

        public Order(long id, long price, long qty, boolean isBuy) {
            this.id = id;
            this.price = price;
            this.qty = qty;
            this.isBuy = isBuy;
            this.active = true;
        }
    }

    static class LockFreeOrderStack {
        static class Node {
            Order item;
            Node next;
            Node(Order item) { this.item = item; }
        }

        AtomicReference<Node> head = new AtomicReference<>(null);

        public void push(Order item) {
            Node newHead = new Node(item);
            Node oldHead;
            do {
                oldHead = head.get();
                newHead.next = oldHead;
            } while (!head.compareAndSet(oldHead, newHead));
        }

        public Order pop() {
            Node oldHead;
            Node newHead;
            do {
                oldHead = head.get();
                if (oldHead == null) return null;
                newHead = oldHead.next;
            } while (!head.compareAndSet(oldHead, newHead));
            return oldHead.item;
        }
    }

    static class SequenceGenerator {
        long buySeq = 0;
        long sellSeq = 0;

        public synchronized long nextBuy() { return ++buySeq; }
        public synchronized long nextSell() { return ++sellSeq; }
    }

    static class OffHeapStore {
        public static long allocate(long orderId) {
            long address = unsafe.allocateMemory(1024);
            unsafe.putLong(address, orderId);
            return address;
        }

        public static void free(long address) {
            if (address != 0) {
                 unsafe.freeMemory(address);
            }
        }
    }

    private LockFreeOrderStack buyOrders = new LockFreeOrderStack();
    private LockFreeOrderStack sellOrders = new LockFreeOrderStack();
    private SequenceGenerator seq = new SequenceGenerator();
    private Map<Long, Order> orderBook = new ConcurrentHashMap<>();
    private volatile boolean running = true;

    public void submitOrder(boolean isBuy, long price, long qty) {
        long id = isBuy ? seq.nextBuy() : seq.nextSell();
        Order order = new Order(id, price, qty, isBuy);
        order.memoryAddress = OffHeapStore.allocate(id);
        orderBook.put(id, order);
        
        if (isBuy) {
            buyOrders.push(order);
        } else {
            sellOrders.push(order);
        }
    }

    public void cancelOrder(long orderId) {
        Order o = orderBook.get(orderId);
        if (o != null) {
            o.active = false;
            OffHeapStore.free(o.memoryAddress);
            o.memoryAddress = 0;
        }
    }

    public void startMatching() {
        new Thread(() -> {
            while (running) {
                Order buy = buyOrders.pop();
                Order sell = sellOrders.pop();

                if (buy == null || sell == null) {
                    if (buy != null) buyOrders.push(buy);
                    if (sell != null) sellOrders.push(sell);
                    continue; 
                }

                if (!buy.active) {
                    if (sell != null) sellOrders.push(sell);
                    continue; 
                }
                if (!sell.active) {
                    if (buy != null) buyOrders.push(buy);
                    continue; 
                }

                if (buy.price >= sell.price) {
                    OffHeapStore.free(buy.memoryAddress);
                    OffHeapStore.free(sell.memoryAddress);
                    buy.active = false;
                    sell.active = false;
                } else {
                    buyOrders.push(buy);
                    sellOrders.push(sell);
                }
            }
        }).start();
    }
}