import static org.junit.jupiter.api.Assertions.assertEquals;
import org.junit.jupiter.api.Test;

public class Test_multiply {
    @Test
    public void testPositiveValues() {
        Calculator calculator = new Calculator();
        assertEquals(6, calculator.multiply(2, 3));
        assertEquals(-10, calculator.multiply(-2, 5));
        assertEquals(49, calculator.multiply(7, 7));
    }

    @Test
    public void testNegativeValues() {
        Calculator calculator = new Calculator();
        assertEquals(-6, calculator.multiply(-2, 3));
        assertEquals(10, calculator.multiply(-2, -5));
        assertEquals(-49, calculator.multiply(-7, 7));
    }

    @Test
    public void testZero() {
        Calculator calculator = new Calculator();
        assertEquals(0, calculator.multiply(0, 5));
        assertEquals(0, calculator.multiply(3, 0));
        assertEquals(0, calculator.multiply(0, 0));
    }

    @Test
    public void testBoundaryValues() {
        Calculator calculator = new Calculator();
        assertEquals(Integer.MAX_VALUE, calculator.multiply(Integer.MAX_VALUE / 2, 2));
        assertEquals(Integer.MIN_VALUE, calculator.multiply(Integer.MIN_VALUE / 2, -2));
    }
}