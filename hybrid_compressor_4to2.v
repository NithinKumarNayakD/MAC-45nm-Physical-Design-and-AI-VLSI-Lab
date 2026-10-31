module hybrid_compressor_4to2 (
    input  x1,
    input  x2,
    input  x3,
    input  x4,
    input  cin,

    input  approximate,

    output sum,
    output carry,
    output cout
);

    wire exact_sum;
    wire exact_carry;
    wire exact_cout;

    wire approx_sum;
    wire approx_carry;
    wire approx_cout;

    // Exact compressor
    compressor_4to2 exact_unit (
        .x1(x1),
        .x2(x2),
        .x3(x3),
        .x4(x4),
        .cin(cin),
        .sum(exact_sum),
        .carry(exact_carry),
        .cout(exact_cout)
    );

    // Approximate compressor
    approx_compressor_4to2 approx_unit (
        .x1(x1),
        .x2(x2),
        .x3(x3),
        .x4(x4),
        .cin(cin),
        .sum(approx_sum),
        .carry(approx_carry),
        .cout(approx_cout)
    );

    // Select accurate or approximate operation
    assign sum   = approximate ? approx_sum   : exact_sum;
    assign carry = approximate ? approx_carry : exact_carry;
    assign cout  = approximate ? approx_cout  : exact_cout;

endmodule