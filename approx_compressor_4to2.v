module approx_compressor_4to2 (
    input x1,
    input x2,
    input x3,
    input x4,
    input cin,
    output sum,
    output carry,
    output cout
);

    assign sum = x1 ^ x2 ^ x3 ^ x4 ^ cin;

    assign carry = (x1 & x2) | (x3 & x4);

    assign cout = cin;

endmodule