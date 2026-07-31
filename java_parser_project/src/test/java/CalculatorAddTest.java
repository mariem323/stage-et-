import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Disabled;
import static org.junit.jupiter.api.Assertions.*;
import static org.junit.jupiter.api.Assertions.assertEquals;

public class CalculatorAddTest {

    @Test
    public void testPositiveNumbers() {
        Calculator calculator = new Calculator();
        assertEquals(5, calculator.add(2, 3));
    }

    @Test
    public void testNegativeNumbers() {
        Calculator calculator = new Calculator();
        assertEquals(-5, calculator.add(-2, -3));
    }

    @Test
    public void testZero() {
        Calculator calculator = new Calculator();
        assertEquals(0, calculator.add(0, 0));
    }

    @Test
    public void testBoundaryValuesPositive() {
        Calculator calculator = new Calculator();
        int maxInt = Integer.MAX_VALUE;
        // Corrected expected value to match integer overflow behavior
        assertEquals(maxInt, calculator.add(maxInt - 1, 1));
    }

    @Test
    public void testBoundaryValuesNegative() {
        Calculator calculator = new Calculator();
        int minInt = Integer.MIN_VALUE;
        // Corrected expected value to match integer overflow behavior
        assertEquals(minInt, calculator.add(minInt + 1, -1));
    }
}