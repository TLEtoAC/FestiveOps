/** Lab | Complete a synthetic order with one durable row per idempotency key. */
package festiveops.shop;

import java.io.IOException;
import java.util.Map;
import java.util.regex.Pattern;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RestController;
import software.amazon.awssdk.core.exception.SdkException;
import software.amazon.awssdk.services.dynamodb.DynamoDbClient;
import software.amazon.awssdk.services.dynamodb.model.*;

@RestController
@ConditionalOnProperty(name = "APP_ROLE", havingValue = "checkout")
class Checkout {
    private static final Logger LOG = LoggerFactory.getLogger(Checkout.class);
    private static final Pattern KEY = Pattern.compile("[a-zA-Z0-9_.:-]{1,128}");
    private final DynamoDbClient orders;
    private final Authorize payment;
    private final String table;
    private final int work;

    @FunctionalInterface
    interface Authorize {
        /** Return synthetic authorization or propagate a transport error or interruption. */
        boolean approved() throws IOException, InterruptedException;
    }

    Checkout(DynamoDbClient orders, Authorize payment, @Value("${ORDERS_TABLE}") String table,
             @Value("${CHECKOUT_WORK}") int work) {
        if (table.isBlank() || work < 0) throw new IllegalArgumentException("Invalid checkout settings");
        this.orders = orders;
        this.payment = payment;
        this.table = table;
        this.work = work;
    }

    /** Return the same confirmation for every completed key, or 503 on downstream failure.
     * Concurrent requests may repeat stateless payment. Only the conditional insert wins.
     * Retrying an ambiguous transport result is safe with the same key.
     */
    @PostMapping("/checkout")
    ResponseEntity<String> checkout(@RequestHeader("Idempotency-Key") String key) {
        if (!KEY.matcher(key).matches()) return ResponseEntity.badRequest().build();
        var id = AttributeValue.fromS(key);
        try {
            var existing = orders.getItem(GetItemRequest.builder().tableName(table)
                    .key(Map.of("orderId", id)).consistentRead(true).build());
            if (!existing.hasItem()) {
                long checksum = checksum(key);
                if (!payment.approved()) return unavailable("payment");
                orders.putItem(PutItemRequest.builder().tableName(table)
                        .item(Map.of("orderId", id, "checksum", AttributeValue.fromN(Long.toString(checksum))))
                        .conditionExpression("attribute_not_exists(orderId)").build());
                LOG.info("Order completed");
            }
        } catch (ConditionalCheckFailedException duplicate) {
            LOG.info("Concurrent order already completed");
        } catch (SdkException storage) {
            return unavailable("orders");
        } catch (IOException transport) {
            return unavailable("payment");
        } catch (InterruptedException interrupted) {
            Thread.currentThread().interrupt();
            return unavailable("interruption");
        }
        return ResponseEntity.ok("completed");
    }

    private ResponseEntity<String> unavailable(String dependency) {
        LOG.atWarn().addKeyValue("dependency", dependency).log("Checkout unavailable");
        return ResponseEntity.status(503).build();
    }

    // Persist the result so the JVM cannot optimize away the configurable CPU work.
    private long checksum(String key) {
        long sum = key.hashCode();
        for (int i = 0; i < work; i++) sum = Long.rotateLeft(sum ^ i, 13) * 31;
        return sum;
    }
}
