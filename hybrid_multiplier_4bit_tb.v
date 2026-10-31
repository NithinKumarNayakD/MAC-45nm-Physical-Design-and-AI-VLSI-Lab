`timescale 1ns/1ps

module hybrid_multiplier_4bit_tb;

    reg [3:0] a;
    reg [3:0] b;

    wire [7:0] product;

    hybrid_multiplier_4bit dut (
        .a(a),
        .b(b),
        .product(product)
    );

    initial begin

        a = 4'd3;
        b = 4'd4;
        #10;
        $display("A=%d B=%d | Product=%d", a, b, product);

        a = 4'd5;
        b = 4'd6;
        #10;
        $display("A=%d B=%d | Product=%d", a, b, product);

        a = 4'd9;
        b = 4'd7;
        #10;
        $display("A=%d B=%d | Product=%d", a, b, product);

        a = 4'd15;
        b = 4'd15;
        #10;
        $display("A=%d B=%d | Product=%d", a, b, product);

        $finish;

    end

endmodule