// Corrected 4-Bit Adder (5-Bit Sum Preserves Carry)
// FIX: Output 'sum' is widened to 5 bits [4:0] so 15 + 1 = 16 (5'b10000).
module adder_4bit (
    input  wire [3:0] a,
    input  wire [3:0] b,
    output wire [4:0] sum
);
    assign sum = a + b;
endmodule
