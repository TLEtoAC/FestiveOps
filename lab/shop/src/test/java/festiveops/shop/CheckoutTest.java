/** Lab | Exercise checkout HTTP responses with an isolated in-memory order stub. */
package festiveops.shop;

import java.net.http.HttpTimeoutException;
import java.util.HashMap;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.Test;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import software.amazon.awssdk.services.dynamodb.DynamoDbClient;
import software.amazon.awssdk.services.dynamodb.model.*;
import static org.junit.jupiter.api.Assertions.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

class CheckoutTest {
    private final Map<String, AttributeValue> row = new HashMap<>();
    private final AtomicInteger calls = new AtomicInteger();

    private final DynamoDbClient orders = new DynamoDbClient() {
        /** Return a consistent read of the single test order without network access. */
        public GetItemResponse getItem(GetItemRequest request) {
            assertTrue(request.consistentRead());
            assertEquals("demo", request.key().get("orderId").s());
            var response = GetItemResponse.builder();
            return (row.isEmpty() ? response : response.item(row)).build();
        }

        /** Emulate conditional insertion or a concurrent writer winning the race. */
        public PutItemResponse putItem(PutItemRequest request) {
            assertEquals("attribute_not_exists(orderId)", request.conditionExpression());
            if (!row.isEmpty()) throw ConditionalCheckFailedException.builder().build();
            row.putAll(request.item());
            return PutItemResponse.builder().build();
        }

        /** No pooled resources belong to the test stub. */
        public void close() {}

        /** Return a local name for SDK diagnostics. */
        public String serviceName() { return "stub"; }
    };

    private MockMvc client(Checkout.Authorize payment) {
        return MockMvcBuilders.standaloneSetup(new Checkout(orders, payment, "orders", 1)).build();
    }

    @Test
    void duplicateOrder() throws Exception {
        var mvc = client(() -> calls.incrementAndGet() == 1);
        for (int i = 0; i < 2; i++) {
            mvc.perform(post("/checkout").header("Idempotency-Key", "demo"))
                    .andExpect(status().isOk()).andExpect(content().string("completed"));
        }
        assertEquals(1, calls.get());
        assertEquals("demo", row.get("orderId").s());
    }

    @Test
    void concurrentWinner() throws Exception {
        client(() -> { row.put("orderId", AttributeValue.fromS("demo")); return true; })
                .perform(post("/checkout").header("Idempotency-Key", "demo"))
                .andExpect(status().isOk()).andExpect(content().string("completed"));
        assertEquals(1, row.size());
    }

    @Test
    void paymentFailure() throws Exception {
        client(() -> { throw new HttpTimeoutException("timeout"); })
                .perform(post("/checkout").header("Idempotency-Key", "demo"))
                .andExpect(status().isServiceUnavailable());
        assertTrue(row.isEmpty());
    }

    @Test
    void paymentRole() throws Exception {
        var mvc = MockMvcBuilders.standaloneSetup(new Payment(0), new Shop("payment")).build();
        mvc.perform(post("/pay")).andExpect(status().isOk());
        mvc.perform(post("/checkout")).andExpect(status().isNotFound());
    }
}
